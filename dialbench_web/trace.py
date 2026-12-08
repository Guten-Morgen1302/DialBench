"""Request-scoped execution tracing for the website.

Every event is produced while the existing engine functions actually run (make_task, render, detect_axis,
_bar_extent, verify_task, score, mock_reply ...). Nothing here re-implements an algorithm: the engine helpers are
called with the engine's own inputs and their return values and measured wall-clock durations are reported.
The generator yields one dict per event; the API serialises them as NDJSON.

Human mode never leaks the ground truth: the `challenge` phase stops after RENDER and emits no values, answer or
verifier measurements; they appear only in the `reveal` phase.
"""

from __future__ import annotations

import hashlib
import os
import time
import uuid
from datetime import datetime, timezone

from dialbench.knobs import APPEARANCE_ONLY, LEVELS
from dialbench.mock import mock_reply
from dialbench.normalize import parse_answer, score
from dialbench.questions import question_for_verifier
from dialbench.render import render
from dialbench.spec import derive_seed
from dialbench.verify import (MARGIN_FRACTION, TICK_MATCH_PX, _bar_extent, axis_span, detect_axis, numeric_tolerance,
                              ratio_tolerance, verify_task)
from dialbench_web import service

STAGES = ["INPUT", "SEED", "SPEC", "DIFFICULTY", "RENDER", "VERIFY", "MODEL", "SCORE", "REPORT"]
DEADLINE_S = 50.0
VALUE_FIELD = {"value_gap": "gap_values", "deception": "deception_values0"}


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M:%S.%f")[:-3]


class Tracer:
    def __init__(self, hidden: bool):
        self.run_id = uuid.uuid4().hex[:12]
        self.seq = 0
        self.t0 = time.perf_counter()
        self.hidden = hidden  # human mode before reveal: no truth in any event
        self.stage_t: dict[str, float] = {}
        self.stage_log: list[dict] = []

    def _base(self, kind: str) -> dict:
        self.seq += 1
        now = time.time()
        return {"type": kind, "run_id": self.run_id, "seq": self.seq, "ts": _iso(now), "epoch_ms": round(now * 1000),
                "t_ms": round((time.perf_counter() - self.t0) * 1000, 1)}

    def log(self, stage: str, level: str, module: str, fn: str, msg: str, data=None, ms: float | None = None) -> dict:
        e = self._base("log")
        e.update(stage=stage, level=level, module=module, fn=fn, msg=msg, data=data,
                 duration_ms=None if ms is None else round(ms, 2), status="ok" if level != "ERROR" else "failed")
        return e

    def artifact(self, kind: str, payload: dict) -> dict:
        e = self._base("artifact")
        e.update(kind=kind, payload=payload)
        return e

    def stage_start(self, stage: str) -> dict:
        self.stage_t[stage] = time.perf_counter()
        e = self._base("stage")
        e.update(stage=stage, status="running", duration_ms=None)
        return e

    def stage_end(self, stage: str, status: str = "done", note: str | None = None) -> dict:
        d = (time.perf_counter() - self.stage_t.get(stage, time.perf_counter())) * 1000
        e = self._base("stage")
        e.update(stage=stage, status=status, duration_ms=round(d, 2), note=note)
        self.stage_log.append({"stage": stage, "status": status, "duration_ms": round(d, 2), "t_end_ms": e["t_ms"],
                               "t_start_ms": round(e["t_ms"] - d, 1)})
        return e

    def skip(self, stage: str, note: str) -> list[dict]:
        s = self.stage_start(stage)
        return [s, self.log(stage, "WARN", "dialbench_web.trace", "skip", note), self.stage_end(stage, "skipped", note)]


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _safe_err(e: Exception) -> str:
    """Provider error text with the API key and access code removed, so the log can name the real cause."""
    from dialbench.env import scrub
    secrets = [os.environ.get(k, "") for k in ("GEMINI_API_KEY", "DIALBENCH_LIVE_CODE", "DIALBENCH_SECRET")]
    return scrub(str(e), [s for s in secrets if s])[:300]


def _timed(fn, *a, **k):
    t = time.perf_counter()
    r = fn(*a, **k)
    return r, (time.perf_counter() - t) * 1000


EARLY = {"INPUT", "SEED", "SPEC", "DIFFICULTY", "RENDER"}


def execute(p: dict, benchmark_ids: set, replay_index: dict):
    """Stream events. In the human `reveal` phase the (already shown) early stages are computed silently."""
    for e in _execute(p, benchmark_ids, replay_index):
        if p.get("phase") == "reveal" and (e.get("stage") in EARLY or e.get("kind") == "chart"):
            continue
        yield e


def _execute(p: dict, benchmark_ids: set, replay_index: dict):
    """p: knob, level, seed, qtype, mode (human|replay|gemini|none; mock only when tests enable it),
    phase (full|challenge|reveal), answer, live_code."""
    mode, phase = p.get("mode", "replay"), p.get("phase", "full")
    knob, level, seed, qtype = p["knob"], p["level"], p["seed"], p.get("qtype", "auto")
    hidden = mode == "human" and phase == "challenge"
    T = Tracer(hidden)
    started = time.perf_counter()

    def late() -> bool:
        return time.perf_counter() - started > DEADLINE_S

    yield T._base("start") | {"mode": mode, "phase": phase, "stages": STAGES, "hidden_truth": hidden}
    # ------------------------------------------------------------------ INPUT
    yield T.stage_start("INPUT")
    yield T.log("INPUT", "INFO", "dialbench_web.api", "execute", "Starting DialBench pipeline",
                {"mode": mode, "phase": phase, "engine_version": service.ENGINE_VERSION})
    try:
        _, ms = _timed(service.check_config, knob, level, seed, qtype)
    except service.TaskError as e:
        yield T.log("INPUT", "ERROR", "dialbench_web.service", "check_config", f"Rejected configuration: {e}")
        yield T.stage_end("INPUT", "failed", str(e))
        yield T._base("done") | {"status": "failed", "error": str(e), "stages": T.stage_log}
        return
    yield T.log("INPUT", "INFO", "dialbench_web.service", "check_config", "Validated seed and configuration",
                {"seed": seed, "knob": knob, "level": level, "qtype": qtype,
                 "allowed_levels": len(LEVELS[knob]), "seed_range": [0, service.SEED_MAX]}, ms)
    yield T.stage_end("INPUT")

    # ------------------------------------------------------------------ SEED
    yield T.stage_start("SEED")
    fields = ["labels", VALUE_FIELD.get(knob, "base_values")]
    derived = {f: derive_seed(seed, f) for f in fields}
    yield T.log("SEED", "INFO", "dialbench.spec", "derive_seed",
                "Each spec field draws from its own seed: sha256(f'{seed}:{field}')[:8] as an integer",
                {"seed": seed, "derived": derived})
    yield T.stage_end("SEED")

    # ------------------------------------------------------------------ SPEC
    yield T.stage_start("SPEC")
    task, ms = _timed(service.make_full_task, knob, level, seed, qtype)
    spec, q = task["spec"], task["question"]
    qv = question_for_verifier(q)
    info = {"labels": list(spec.labels), "n_bars": spec.n, "family": spec.family}
    if not hidden:
        info["values"] = list(spec.values)
    else:
        info["values"] = "withheld in human mode until reveal"
    yield T.log("SPEC", "INFO", "dialbench.knobs", "make_task", "Generated numerical scene specification", info, ms)
    qinfo = {"qtype": q["qtype"], "text": service.display_question(q)}
    if not hidden:
        qinfo["ground_truth"] = q["answer"]
    else:
        qinfo["ground_truth"] = "withheld in human mode until reveal"
    yield T.log("SPEC", "INFO", "dialbench.questions", "build_question", "Generated question; ground truth fixed before any pixel exists", qinfo)
    if not hidden:
        yield T.log("SPEC", "INFO", "dialbench.spec", "SceneSpec.spec_hash", "Scene spec hash",
                    {"spec_hash": spec.spec_hash(), "task_id": task["task_id"]})
    yield T.stage_end("SPEC")

    # ------------------------------------------------------------------ DIFFICULTY
    yield T.stage_start("DIFFICULTY")
    style = spec.style_dict()
    diff = {"knob": knob, "level": level, "setting": LEVELS[knob][level], "label": service.level_label(knob, level),
            "levels": LEVELS[knob], "appearance_only": knob in APPEARANCE_ONLY,
            "style": {k: v for k, v in style.items() if k != "colors"}, "n_colors": len(style.get("colors", ()))}
    if "realized_delta_e" in task["knob"]:
        diff["realized_delta_e"] = task["knob"]["realized_delta_e"]
    if "visual_ratio" in task["knob"] and not hidden:
        diff["visual_ratio_suggested_by_bar_heights"] = task["knob"]["visual_ratio"]
    yield T.log("DIFFICULTY", "INFO", "dialbench.knobs", "make_task",
                f"Applied difficulty transformation: {service.level_label(knob, level)}", diff)
    if knob in APPEARANCE_ONLY:
        yield T.log("DIFFICULTY", "INFO", "dialbench.pipeline", "clean_twin",
                    "Appearance-only knob: verification will gate on a clean twin with identical geometry")
    yield T.stage_end("DIFFICULTY")

    # ------------------------------------------------------------------ RENDER
    yield T.stage_start("RENDER")
    with service._RENDER_SLOTS:
        (png, sidecar), ms = _timed(render, spec)
        twin_png = twin_sidecar = None
        if knob in APPEARANCE_ONLY:
            (twin_png, twin_sidecar), tms = _timed(render, spec, clean=True)
            yield T.log("RENDER", "INFO", "dialbench.render", "render(clean=True)", "Rendered clean twin for verification",
                        {"png_bytes": len(twin_png), "sha256": _sha(twin_png)[:16]}, tms)
    arr = service._arr(png)
    yield T.log("RENDER", "INFO", "dialbench.render", "render", "Rendered chart with Matplotlib (Agg)",
                {"width": sidecar["width"], "height": sidecar["height"], "pixel_array": list(arr.shape), "png_bytes": len(png),
                 "sha256": _sha(png)[:16], "bars_in_sidecar": len(sidecar["bars"]),
                 "axis_ticks_in_sidecar": len(sidecar["axis"]["ticks"])}, ms)
    token = service.sign_token(knob, level, seed, qtype)
    yield T.artifact("chart", {"image": service.data_url(png), "width": sidecar["width"], "height": sidecar["height"],
                               "question": service.display_question(q), "qtype": q["qtype"], "labels": list(spec.labels),
                               "task_id": task["task_id"], "token": token, "in_benchmark": task["task_id"] in benchmark_ids,
                               "level_label": service.level_label(knob, level)})
    yield T.stage_end("RENDER")

    if hidden:
        yield T._base("done") | {"status": "awaiting_answer", "token": token, "stages": T.stage_log,
                                  "note": "Human mode: submit your answer, then reveal to run VERIFY, SCORE and REPORT."}
        return
    if late():
        yield T._base("done") | {"status": "failed", "error": "timeout", "stages": T.stage_log}
        return

    # ------------------------------------------------------------------ VERIFY
    yield T.stage_start("VERIFY")
    yield T.log("VERIFY", "INFO", "dialbench.verify", "verify_task", "Starting pixel-level verification",
                {"method": "metadata-assisted independent pixel verification",
                 "image": "clean twin" if twin_png else "exact image shown to the model"})
    gate_arr = service._arr(twin_png) if twin_png else arr
    gate_sc = twin_sidecar if twin_png else sidecar
    (spine, tick_rows, base), ms = _timed(detect_axis, gate_arr)
    yield T.log("VERIFY", "INFO", "dialbench.verify", "detect_axis", "Detected axis spine, tick rows and baseline from pixels alone",
                {"spine_column": spine, "tick_rows": [float(r) for r in tick_rows], "baseline_rows": base}, ms)
    ticks = gate_sc["axis"]["ticks"]
    xchk = []
    for t in ticks:
        near = min(tick_rows, key=lambda r: abs(r - t["y_px"])) if len(tick_rows) else None
        xchk.append({"value": t["value"], "sidecar_y": t["y_px"], "detected_y": near,
                     "delta_px": None if near is None else round(abs(near - t["y_px"]), 2),
                     "match": near is not None and abs(near - t["y_px"]) <= TICK_MATCH_PX})
    yield T.log("VERIFY", "INFO" if all(x["match"] for x in xchk) else "WARN", "dialbench.verify", "verify_task",
                f"Pixel-only axis cross-check (tick match tolerance {TICK_MATCH_PX}px)", {"ticks": xchk})
    lo, hi = min(ticks, key=lambda t: t["value"]), max(ticks, key=lambda t: t["value"])
    scale = (hi["value"] - lo["value"]) / (lo["y_px"] - hi["y_px"])
    calib = {"v0": lo["value"], "y0": lo["y_px"], "v1": hi["value"], "y1": hi["y_px"], "scale": scale}
    yield T.log("VERIFY", "INFO", "dialbench.verify", "verify_task.value_at",
                "Axis calibration from lowest and highest tick", calib)
    overlay = {"width": sidecar["width"], "height": sidecar["height"], "spine_column": spine,
               "tick_rows": [{"y": float(r)} for r in tick_rows], "baseline_rows": base, "ticks": xchk, "bars": []}
    yield T.artifact("overlay_axis", overlay)
    bars_out = []
    for i, bar in enumerate(gate_sc["bars"]):
        ext, bms = _timed(_bar_extent, gate_arr, bar, False)
        row = {"label": bar["label"], "x0": bar["x0"], "x1": bar["x1"], "color": bar["color"], "top": None, "bottom": None,
               "height_px": None, "recovered": None, "true_value": spec.values[i]}
        if ext is not None:
            top, bottom = ext
            row.update(top=top, bottom=bottom, height_px=(bottom + 1) - top,
                       recovered=round(lo["value"] + (lo["y_px"] - top) * scale, 2))
        bars_out.append(row)
        yield T.log("VERIFY", "INFO" if ext else "WARN", "dialbench.verify", "_bar_extent",
                    f"Measured bar {bar['label']}: " + ("top/bottom rows found" if ext else "bar not separable"),
                    {k: row[k] for k in ("label", "x0", "x1", "top", "bottom", "height_px", "recovered", "true_value")}, bms)
        yield T.artifact("overlay_bar", {"index": i, **row})
    res, ms = _timed(verify_task, gate_arr, gate_sc, qv)
    mism = [b["label"] for j, b in enumerate(bars_out)
            if b["recovered"] is not None and j < len(res.recovered) and abs(b["recovered"] - res.recovered[j]) > 0.011]
    yield T.log("VERIFY", "INFO", "dialbench.verify", "verify_task", f"Verifier result: {res.status}",
                {"status": res.status, "reason": res.reason, "answer": res.answer, "recovered": res.recovered,
                 "margin_px": res.margin_px, "trace_matches_verifier": not mism}, ms)
    h = gate_sc["height"]
    gate_px = round(MARGIN_FRACTION * h, 2)
    yield T.log("VERIFY", "INFO", "dialbench.verify", "MARGIN_FRACTION",
                "Ambiguity gate: a comparison is dropped if the pixel gap is below 0.75% of the chart height",
                {"fraction": MARGIN_FRACTION, "chart_height_px": h, "gate_px": gate_px, "margin_px": res.margin_px,
                 "passes": res.margin_px is None or res.margin_px >= gate_px})
    truth = q["answer"]
    span = axis_span(gate_sc)
    if q["qtype"] == "read_value":
        tol = numeric_tolerance(float(truth), span)
    elif q["qtype"] == "ratio":
        tol = ratio_tolerance(float(truth))
    else:
        tol = None
    agree = service._agree_for(q, res, gate_sc)
    yield T.log("VERIFY", "INFO" if agree else "WARN", "dialbench.pipeline", "_agree_for",
                "Compared verifier answer with the ground truth",
                {"ground_truth": truth, "pixel_answer": res.answer, "tolerance": tol, "axis_span": span,
                 "agrees": None if agree is None else bool(agree)})
    degraded = None
    if twin_png:
        deg, dms = _timed(verify_task, arr, sidecar, qv, True)
        degraded = {"status": deg.status, "reason": deg.reason, "answer": deg.answer,
                    "agrees": bool(service._agree_for(q, deg, sidecar))}
        yield T.log("VERIFY", "INFO", "dialbench.verify", "verify_task(tolerant=True)",
                    "Tolerant check on the degraded image actually shown", degraded, dms)
    verification = {"status": res.status, "reason": res.reason, "agrees": None if agree is None else bool(agree),
                    "truth": truth, "pixel_answer": res.answer, "tolerance": tol, "axis_span": span, "calibration": calib,
                    "gate_px": gate_px, "margin_px": res.margin_px, "bars": bars_out, "qtype": q["qtype"],
                    "question": {k: qv.get(k) for k in ("label", "a", "b") if qv.get(k)}, "degraded": degraded,
                    "chart_height_px": h, "mode": "clean twin" if twin_png else "shown image",
                    "margin_fraction": MARGIN_FRACTION, "tick_match_px": TICK_MATCH_PX,
                    "image": {"width": sidecar["width"], "height": sidecar["height"]}}
    yield T.artifact("verification", verification)
    yield T.stage_end("VERIFY", "done" if res.status == "ok" else "failed",
                      None if res.status == "ok" else f"{res.status}: {res.reason}")
    if late():
        yield T._base("done") | {"status": "failed", "error": "timeout", "stages": T.stage_log}
        return

    # ------------------------------------------------------------------ MODEL
    reply = None
    model_meta: dict = {}
    labels = list(spec.labels)
    live_info = None
    accepted = res.status == "ok" and agree is not False
    if mode == "none":
        yield from T.skip("MODEL", "Verification-only run: no model was asked")
    elif mode == "human":
        if p.get("answer"):
            yield T.stage_start("MODEL")
            reply = f"ANSWER: {p['answer'].strip()}"
            model_meta = {"model": "human", "mode": "human"}
            yield T.log("MODEL", "INFO", "dialbench_web.api", "answer", "Human answer received", {"answer": p["answer"]})
            yield T.stage_end("MODEL")
        else:
            yield from T.skip("MODEL", "No human answer submitted (answer revealed without answering)")
    elif not accepted:
        yield from T.skip("MODEL", f"Task rejected by the verifier ({res.status}: {res.reason}); models are asked only about verified tasks")
    elif mode == "mock":
        yield T.stage_start("MODEL")
        if not service.mock_enabled():
            yield T.log("MODEL", "ERROR", "dialbench_web.service", "mock_enabled",
                        "The mock model is not available on this deployment (automated tests only)")
            yield T.stage_end("MODEL", "failed", "mock model unavailable")
        else:
            yield T.log("MODEL", "INFO", "dialbench.mock", "mock_reply", "Running model: Mock (SIMULATED, tests only)")
            reply, ms = _timed(mock_reply, {"seed": seed, "spec": spec.to_dict(), "question": q, "knob": task["knob"]})
            model_meta = {"model": "mock", "mode": "simulated"}
            yield T.log("MODEL", "INFO", "dialbench.mock", "mock_reply", "Simulated model replied", {"reply": reply}, ms)
            yield T.stage_end("MODEL")
    elif mode == "replay":
        yield T.stage_start("MODEL")
        rec = replay_index.get(task["task_id"])
        if rec is None:
            yield T.log("MODEL", "WARN", "dialbench_web.benchmark", "replay_index",
                        "No recorded Gemini response exists for this exact task; nothing is substituted",
                        {"task_id": task["task_id"]})
            yield T.stage_end("MODEL", "skipped", "no recorded response for this task")
        else:
            reply = rec["reply"]
            model_meta = {"model": rec["model"], "mode": "replayed"}
            yield T.log("MODEL", "INFO", "dialbench_web.benchmark", "replay_index",
                        f"RECORDED response of {rec['model']} (historical benchmark run, not a fresh inference)",
                        {"reply": reply, "input_tokens": rec["input_tokens"], "output_tokens": rec["output_tokens"]})
            yield T.stage_end("MODEL")
    elif mode == "gemini":
        yield T.stage_start("MODEL")
        yield T.log("MODEL", "INFO", "dialbench_web.service", "live_call", "Live Gemini request",
                    {"sent_to_model": ["chart image (sha256 %s)" % _sha(png)[:16], "question text"],
                     "withheld": ["ground truth", "verifier measurements", "scene values"], "question": service.display_question(q)})
        try:
            live_info, ms = _timed(service.live_call, q, png, labels, span, p.get("live_code"))
        except PermissionError as e:
            yield T.log("MODEL", "ERROR", "dialbench_web.service", "live_call", f"Live inference blocked: {e}",
                        {"missing": service.live_missing(), "fallback_used": False})
            yield T.stage_end("MODEL", "failed", "live inference blocked")
        except Exception as e:  # noqa: BLE001  provider error: reported, never replaced by recorded/mock data
            yield T.log("MODEL", "ERROR", "dialbench.providers", "GeminiAdapter.call",
                        f"Provider call failed ({type(e).__name__}): {_safe_err(e)}. No fallback response is substituted",
                        {"fallback_used": False})
            yield T.stage_end("MODEL", "failed", f"provider error ({type(e).__name__})")
        else:
            reply = live_info["reply"]
            model_meta = {"model": live_info["model"], "mode": "live"}
            yield T.log("MODEL", "INFO", "dialbench.providers", "GeminiAdapter.call", f"LIVE response from {live_info['model']}",
                        {"reply": reply, "latency_ms": live_info["latency_ms"], "input_tokens": live_info["input_tokens"],
                         "output_tokens": live_info["output_tokens"], "estimated_cost_usd": live_info["cost_usd"],
                         "finish_reason": live_info["finish_reason"]}, ms)
            yield T.stage_end("MODEL")
    else:
        yield from T.skip("MODEL", f"Unknown mode {mode}")

    # ------------------------------------------------------------------ SCORE
    verdict = None
    parsed = None
    if reply is None:
        yield from T.skip("SCORE", "nothing to score")
    else:
        yield T.stage_start("SCORE")
        ans = parse_answer(reply)
        yield T.log("SCORE", "INFO", "dialbench.normalize", "parse_answer", "Extracted the final ANSWER line", {"answer": ans})
        parsed = service._parse_for_display(q, labels, reply)
        verdict, ms = _timed(score, q, truth, reply, labels, span)
        if live_info and live_info["verdict"] == "truncated":
            verdict = "truncated"
        yield T.log("SCORE", "INFO" if verdict == "correct" else "WARN", "dialbench.normalize", "score",
                    f"Scored against the mathematical ground truth: {verdict}",
                    {"parsed": parsed, "ground_truth": truth, "tolerance": tol, "verdict": verdict}, ms)
        yield T.stage_end("SCORE")

    # ------------------------------------------------------------------ REPORT
    yield T.stage_start("REPORT")
    total = round((time.perf_counter() - started) * 1000, 1)
    summary = {"seed": seed, "knob": knob, "level": level, "level_label": service.level_label(knob, level),
               "qtype": q["qtype"], "question": service.display_question(q), "task_id": task["task_id"],
               "spec_hash": spec.spec_hash(), "png_sha256": _sha(png), "ground_truth": truth,
               "pixel_answer": res.answer, "verification_status": res.status, "verification_agrees": verification["agrees"],
               "model": model_meta or None, "reply": reply, "parsed": parsed, "verdict": verdict,
               "bars_detected": sum(b["height_px"] is not None for b in bars_out), "total_ms": total,
               "live": live_info and {k: live_info[k] for k in ("latency_ms", "input_tokens", "output_tokens", "cost_usd", "finish_reason")}}
    yield T.log("REPORT", "INFO", "dialbench_web.trace", "execute", "Final report assembled",
                {k: v for k, v in summary.items() if k != "reply"})
    yield T.artifact("summary", summary)
    yield T.stage_end("REPORT")
    yield T._base("done") | {"status": "ok", "summary": summary, "stages": T.stage_log, "total_ms": total}

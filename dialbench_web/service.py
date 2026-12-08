"""Glue between the HTTP API and the DialBench engine.

Everything here calls existing engine functions (make_task, render, verify_task, score, mock_reply, the Gemini
adapter). State is never stored on the server: a task is fully described by (knob, level, seed, qtype) and is
rebuilt deterministically on every request, so any serverless instance can answer any request.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import os
import threading
import time
from functools import lru_cache

os.environ.setdefault("MPLCONFIGDIR", "/tmp/dialbench-mpl")  # the deployed filesystem is read-only except /tmp

import numpy as np  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

from dialbench import __version__ as ENGINE_VERSION  # noqa: E402
from dialbench.knobs import APPEARANCE_ONLY, BASE_N, KNOBS, LEVELS, SEED_INDEX, make_task  # noqa: E402
from dialbench.mock import mock_reply  # noqa: E402
from dialbench.normalize import match_label, parse_answer, parse_number, score  # noqa: E402
from dialbench.pipeline import _agree_for  # noqa: E402
from dialbench.providers import DEFAULT_PRICES, call_cost  # noqa: E402
from dialbench.questions import build_question, question_for_verifier  # noqa: E402
from dialbench.render import render  # noqa: E402
from dialbench.spec import derive_seed  # noqa: E402
from dialbench.verify import (  # noqa: E402
    MARGIN_FRACTION, _bar_extent, axis_span, detect_axis, numeric_tolerance, ratio_tolerance, verify_task)

ALL_KNOBS = KNOBS + ("deception",)
SEED_MAX = 9_999_999
QTYPES = ("auto", "argmax", "read_value", "compare_two")
KNOB_INFO = {
    "category_count": ("Number of bars", "More bars on the chart; the first three bars and their values never change."),
    "value_gap": ("Value gap", "The gap between the two tallest bars shrinks from 40% to 4% of the maximum."),
    "color_similarity": ("Color similarity", "Bars get closer in color (CIEDE2000 distance 40 down to 5); labels move to a legend."),
    "clutter": ("Visual clutter", "Gridlines plus 0 to 6 distractor lines drawn over the bars."),
    "axis_mode": ("Axis truncation", "The same chart with the y-axis starting at zero or above it."),
    "deception": ("Deceptive charts", "Same data and the same ratio question on an honest axis and on truncated axes that exaggerate the gap."),
}
LEVEL_LABELS = {"deception": ["honest axis", "truncated axis", "strongly truncated axis"],
                "axis_mode": ["zero baseline", "truncated baseline"]}
_RENDER_SLOTS = threading.BoundedSemaphore(3)
_GEMINI_CALLS: list[float] = []  # per-instance only; NOT a global rate limit (see live_gemini_enabled)


class TaskError(ValueError):
    """A request that names an unsupported task."""


# ---------------------------------------------------------------- tokens
def _secret() -> bytes:
    s = os.environ.get("DIALBENCH_SECRET")
    return s.encode() if s else hashlib.sha256(b"dialbench-development-only").digest()


def secret_configured() -> bool:
    return bool(os.environ.get("DIALBENCH_SECRET"))


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def sign_token(knob: str, level: int, seed: int, qtype: str) -> str:
    body = _b64(json.dumps({"k": knob, "l": level, "s": seed, "q": qtype, "v": ENGINE_VERSION},
                           separators=(",", ":"), sort_keys=True).encode())
    return f"{body}.{_b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest()[:16])}"


def read_token(token: str) -> tuple[str, int, int, str]:
    try:
        body, sig = token.split(".")
        good = _b64(hmac.new(_secret(), body.encode(), hashlib.sha256).digest()[:16])
        if not hmac.compare_digest(sig, good):
            raise ValueError("bad signature")
        p = json.loads(_unb64(body))
        return p["k"], int(p["l"]), int(p["s"]), p["q"]
    except Exception as e:  # noqa: BLE001
        raise TaskError("invalid or tampered task token") from e


# ---------------------------------------------------------------- tasks
def level_label(knob: str, level: int) -> str:
    if knob in LEVEL_LABELS:
        return LEVEL_LABELS[knob][level]
    v = LEVELS[knob][level]
    return {"category_count": f"{v} bars", "value_gap": f"{round(v * 100)}% gap",
            "color_similarity": f"color distance {v}", "clutter": f"{v} distractor lines"}[knob]


def check_config(knob: str, level: int, seed: int, qtype: str) -> None:
    if knob not in ALL_KNOBS:
        raise TaskError(f"unknown difficulty dimension '{knob}'")
    if not 0 <= level < len(LEVELS[knob]):
        raise TaskError(f"level must be 0 to {len(LEVELS[knob]) - 1} for {knob}")
    if not 0 <= seed <= SEED_MAX:
        raise TaskError(f"seed must be between 0 and {SEED_MAX}")
    if qtype not in QTYPES:
        raise TaskError(f"question type must be one of {', '.join(QTYPES)}")
    if qtype != "auto" and not allowed_qtype(knob, qtype):
        raise TaskError(f"'{qtype}' questions are not supported for {knob}; use auto")


def allowed_qtype(knob: str, qtype: str) -> bool:
    if qtype == "auto":
        return True
    if knob == "deception":
        return False  # always the ratio question
    if knob == "value_gap" and qtype == "read_value":
        return False  # the engine never asks value_gap tasks to read a value
    return True


def _override_question(knob: str, labels: list, values: list, seed: int, qtype: str) -> dict:
    if qtype == "argmax":
        return build_question("argmax", labels, values)
    pool = labels[:BASE_N] if knob == "category_count" else labels  # keep the pair invariant for added bars
    if qtype == "read_value":
        return build_question("read_value", labels, values, label=pool[derive_seed(seed, "ui_pick") % len(pool)])
    if knob == "value_gap":  # the top two never swap places across levels
        top = sorted(range(len(values)), key=lambda i: -values[i])
        return build_question("compare_two", labels, values, a=labels[top[0]], b=labels[top[1]])
    i = derive_seed(seed, "ui_a") % len(pool)
    j = derive_seed(seed, "ui_b") % (len(pool) - 1)
    j += j >= i
    return build_question("compare_two", labels, values, a=pool[i], b=pool[j])


def make_full_task(knob: str, level: int, seed: int, qtype: str = "auto") -> dict:
    check_config(knob, level, seed, qtype)
    made = make_task(knob, level, seed)
    spec, q, meta = made["spec"], made["question"], dict(made["knob"])
    if qtype != "auto":
        q = _override_question(knob, list(spec.labels), list(spec.values), seed, qtype)
        meta["qtype_override"] = qtype
    key = spec.canonical_json() + json.dumps(q, sort_keys=True) + json.dumps(meta, sort_keys=True)
    return {"task_id": hashlib.sha256(key.encode()).hexdigest()[:16], "seed": seed, "spec": spec, "question": q,
            "knob": meta}


@lru_cache(maxsize=96)
def build_bundle(knob: str, level: int, seed: int, qtype: str, _engine: str = ENGINE_VERSION) -> dict:
    """Task + rendered image (+ clean twin for appearance-only knobs). Deterministic, so safely cacheable."""
    t0 = time.perf_counter()
    task = make_full_task(knob, level, seed, qtype)
    with _RENDER_SLOTS:
        png, sidecar = render(task["spec"])
        twin_png = twin_sidecar = None
        if knob in APPEARANCE_ONLY:
            twin_png, twin_sidecar = render(task["spec"], clean=True)
    return {"task": task, "png": png, "sidecar": sidecar, "twin_png": twin_png, "twin_sidecar": twin_sidecar,
            "generate_ms": round((time.perf_counter() - t0) * 1000)}


def display_question(q: dict) -> str:
    return q["text"].split(" End your reply")[0]


def data_url(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _arr(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


def public_task(bundle: dict, token: str, benchmark_ids: set) -> dict:
    t = bundle["task"]
    knob, level = t["knob"]["name"], t["knob"]["level"]
    return {"token": token, "task_id": t["task_id"], "seed": t["seed"], "knob": knob, "level": level,
            "level_label": level_label(knob, level), "qtype": t["question"]["qtype"],
            "question": display_question(t["question"]), "image": data_url(bundle["png"]),
            "width": bundle["sidecar"]["width"], "height": bundle["sidecar"]["height"],
            "bars": len(t["spec"].labels), "labels": list(t["spec"].labels), "generate_ms": bundle["generate_ms"],
            "in_benchmark": t["task_id"] in benchmark_ids, "verification_available": True}


# ---------------------------------------------------------------- verification
def _annotate(png: bytes, sidecar: dict, recovered: list) -> bytes:
    """Draw what the verifier measured on the image the model sees: bar tops (green) and detected ticks (blue)."""
    arr = _arr(png)
    im = Image.fromarray(arr.copy())
    d = ImageDraw.Draw(im)
    spine, tick_rows, _ = detect_axis(arr)
    if spine is not None:
        for r in tick_rows:
            d.line([(spine - 12, r), (spine - 2, r)], fill=(30, 100, 255), width=2)
    for i, bar in enumerate(sidecar["bars"]):
        ext = _bar_extent(arr, bar, tolerant=True)
        if ext is None:
            continue
        x0, x1 = int(bar["x0"]), int(bar["x1"])
        d.line([(x0, ext[0]), (x1, ext[0])], fill=(0, 200, 90), width=2)
        if i < len(recovered):
            d.text((x0 + 2, max(0, ext[0] - 13)), f"{recovered[i]:g}", fill=(0, 120, 50))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def verify_bundle(bundle: dict, evidence_image: bool = True) -> dict:
    t0 = time.perf_counter()
    task = bundle["task"]
    q = task["question"]
    qv = question_for_verifier(q)
    shown, sidecar = _arr(bundle["png"]), bundle["sidecar"]
    degraded = None
    if bundle["twin_png"]:  # appearance-only knob: gate on the clean twin, check the shown image separately
        gate_arr, gate_sc = _arr(bundle["twin_png"]), bundle["twin_sidecar"]
        res = verify_task(gate_arr, gate_sc, qv)
        deg = verify_task(shown, sidecar, qv, tolerant=True)
        degraded = {"status": deg.status, "reason": deg.reason, "agrees": bool(_agree_for(q, deg, sidecar)),
                    "answer": deg.answer}
        mode = "clean twin (same geometry, no clutter or similar colors); degraded image checked separately"
    else:
        gate_arr, gate_sc = shown, sidecar
        res = verify_task(shown, sidecar, qv)
        mode = "the exact image shown to the model"
    agree = _agree_for(q, res, gate_sc)
    span = axis_span(gate_sc)
    truth = q["answer"]
    tol = (numeric_tolerance(float(truth), span) if q["qtype"] == "read_value"
           else ratio_tolerance(float(truth)) if q["qtype"] == "ratio" else None)
    spine, tick_rows, base = detect_axis(gate_arr)
    ticks = gate_sc["axis"]["ticks"]
    lo, hi = min(ticks, key=lambda x: x["value"]), max(ticks, key=lambda x: x["value"])
    bars = []
    for i, bar in enumerate(gate_sc["bars"]):
        rec = res.recovered[i] if i < len(res.recovered) else None
        true_v = task["spec"].values[i]
        bars.append({"label": bar["label"], "true_value": true_v, "recovered": rec,
                     "error": None if rec is None else round(rec - true_v, 3)})
    status = res.status
    evidence = {
        "mode": mode, "axis_truncated": gate_sc["axis"]["truncated"],
        "calibration": {"low_tick": lo, "high_tick": hi},
        "detected": {"spine_column": spine, "tick_rows": [float(r) for r in tick_rows],
                     "baseline_rows": None if base is None else list(base)},
        "ticks": ticks, "bars": bars,
        "ambiguity_gate_px": round(MARGIN_FRACTION * gate_sc["height"], 2),
        "margin_px": None if res.margin_px is None else round(res.margin_px, 2),
        "method": "metadata-assisted pixel verification: axis ticks and bar tops are measured in the pixels and "
                  "calibrated with the lowest and highest tick; the renderer's sidecar only says where to look",
    }
    out = {"truth": truth, "pixel_answer": res.answer, "status": status, "reason": res.reason,
           "agrees": None if agree is None else bool(agree), "tolerance": tol, "evidence": evidence,
           "degraded": degraded, "verify_ms": 0}
    if evidence_image:
        out["evidence_image"] = data_url(_annotate(bundle["png"], sidecar, res.recovered))
    out["verify_ms"] = round((time.perf_counter() - t0) * 1000)
    return out


# ---------------------------------------------------------------- answers and models
def _parse_for_display(q: dict, labels: list, reply: str):
    ans = parse_answer(reply)
    if ans is None:
        return None
    if q["qtype"] in ("read_value", "ratio"):
        return parse_number(ans)
    return match_label(ans, labels)


def explain(verdict: str, q: dict, truth) -> str:
    if verdict == "correct":
        return "Matches the verified answer."
    if verdict == "wrong":
        return f"The verified answer is {truth}."
    return ("The answer could not be parsed: give a single label or number (not a range, not two labels, "
            "not a value like 12K).")


def answer_task(bundle: dict, answer: str) -> dict:
    task, sidecar = bundle["task"], bundle["sidecar"]
    q, labels = task["question"], list(task["spec"].labels)
    reply = f"ANSWER: {answer.strip()}"
    verdict = score(q, q["answer"], reply, labels, axis_span(sidecar))
    return {"submitted": answer, "parsed": _parse_for_display(q, labels, reply), "verdict": verdict,
            "truth": q["answer"], "explanation": explain(verdict, q, q["answer"])}


LIVE_ENV = ("DIALBENCH_LIVE_GEMINI", "GEMINI_API_KEY", "GEMINI_MODEL", "DIALBENCH_LIVE_CODE")
LIVE_TEMPERATURE, LIVE_MAX_TOKENS = 0.0, 8192  # request settings of the live Gemini call (also quoted in the PDF report)
_LIVE_SLOTS = threading.BoundedSemaphore(2)  # at most two simultaneous provider calls per instance


def mock_enabled() -> bool:
    """The mock adapter exists for automated tests only. It is never offered on the public site."""
    return os.environ.get("DIALBENCH_ENABLE_MOCK") == "1"


def live_missing() -> list[str]:
    """Names (never values) of the server-side variables that still have to be configured for live Gemini."""
    miss = []
    if os.environ.get("DIALBENCH_LIVE_GEMINI") != "1":
        miss.append("DIALBENCH_LIVE_GEMINI=1")
    for k in ("GEMINI_API_KEY", "GEMINI_MODEL"):
        if not os.environ.get(k):
            miss.append(k)
    return miss


def live_gemini_enabled() -> bool:
    return not live_missing()


def live_access_ok(code: str | None) -> bool:
    expected = os.environ.get("DIALBENCH_LIVE_CODE", "")
    if not expected:  # no access code configured: live is open (still limited by the per-instance hourly cap)
        return True
    return bool(code) and hmac.compare_digest(code.encode(), expected.encode())


def live_call(q: dict, png: bytes, labels: list, span: float, code: str | None) -> dict:
    """One genuine Gemini call. Sends only the image and the question text; never the answer or verifier data.
    Raises PermissionError (blocked) or a provider exception (reported as an error, never replaced by a fallback)."""
    miss = live_missing()
    if miss:
        raise PermissionError("Live Gemini is not configured on this deployment. Set these Vercel environment "
                              f"variables (server-side): {', '.join(miss)}.")
    if not live_access_ok(code):
        raise PermissionError("Live Gemini needs the access code (the value of DIALBENCH_LIVE_CODE). "
                              "Ask the owner for it.")
    cap = int(os.environ.get("DIALBENCH_LIVE_MAX_PER_HOUR", "20"))
    now = time.time()
    _GEMINI_CALLS[:] = [c for c in _GEMINI_CALLS if now - c < 3600]
    if len(_GEMINI_CALLS) >= cap:
        raise PermissionError(f"Live Gemini hourly limit reached on this instance ({cap} calls). "
                              "This is a per-instance counter, not a global cap.")
    _GEMINI_CALLS.append(now)
    from dialbench.providers import GeminiAdapter  # imported lazily: the key is read only when enabled

    adapter = GeminiAdapter(os.environ["GEMINI_MODEL"], os.environ["GEMINI_API_KEY"])
    t0 = time.perf_counter()
    with _LIVE_SLOTS:
        resp = adapter.call(q["text"], png, LIVE_TEMPERATURE, LIVE_MAX_TOKENS)
    latency = round((time.perf_counter() - t0) * 1000)
    verdict = score(q, q["answer"], resp.text, labels, span)
    if verdict == "unparseable" and resp.finish_reason == "MAX_TOKENS":
        verdict = "truncated"
    return {"model": adapter.model, "mode": "live", "reply": resp.text, "parsed": _parse_for_display(q, labels, resp.text),
            "verdict": verdict, "truth": q["answer"], "latency_ms": latency, "input_tokens": resp.input_tokens,
            "output_tokens": resp.output_tokens, "cost_usd": call_cost(resp, DEFAULT_PRICES),
            "finish_reason": resp.finish_reason, "note": "A live call to the real model."}


def evaluate_task(bundle: dict, model: str, replay_index: dict, live_code: str | None = None) -> dict:
    task, sidecar = bundle["task"], bundle["sidecar"]
    q, labels = task["question"], list(task["spec"].labels)
    span = axis_span(sidecar)
    t0 = time.perf_counter()
    if model == "mock":
        if not mock_enabled():
            raise PermissionError("The mock model is not available on this deployment (it exists for automated tests only).")
        reply = mock_reply({"seed": task["seed"], "spec": task["spec"].to_dict(), "question": q, "knob": task["knob"]})
        verdict = score(q, q["answer"], reply, labels, span)
        return {"model": "mock", "mode": "simulated", "reply": reply, "parsed": _parse_for_display(q, labels, reply),
                "verdict": verdict, "truth": q["answer"], "latency_ms": round((time.perf_counter() - t0) * 1000),
                "input_tokens": None, "output_tokens": None, "cost_usd": None,
                "note": "Simulated by DialBench's built-in mock model (a synthetic accuracy curve). Not a real AI."}
    if model == "replay":
        rec = replay_index.get(task["task_id"])
        if rec is None:
            raise TaskError("This exact task is not in the recorded 750-task benchmark. Use a benchmark seed "
                            "(shown as 'in benchmark').")
        reply = rec["reply"]
        return {"model": rec["model"], "mode": "replayed", "reply": reply,
                "parsed": _parse_for_display(q, labels, reply), "verdict": rec["verdict"], "truth": q["answer"],
                "latency_ms": None, "input_tokens": rec["input_tokens"], "output_tokens": rec["output_tokens"],
                "cost_usd": call_cost_tokens(rec["input_tokens"], rec["output_tokens"]),
                "note": "A real Gemini answer recorded during the benchmark run. No new model call was made."}
    if model == "gemini":
        return live_call(q, bundle["png"], labels, span, live_code)
    raise TaskError("model must be replay or gemini")


def call_cost_tokens(i: int, o: int) -> float:
    return (i * DEFAULT_PRICES["input_per_mtok"] + o * DEFAULT_PRICES["output_per_mtok"]) / 1e6


def capabilities() -> dict:
    return {
        "chart_types": ["bar"],
        "difficulty_dimensions": [
            {"id": k, "name": KNOB_INFO[k][0], "description": KNOB_INFO[k][1],
             "levels": [{"level": i, "value": v, "label": level_label(k, i)} for i, v in enumerate(LEVELS[k])],
             "question_types": [qt for qt in QTYPES if allowed_qtype(k, qt)],
             "appearance_only": k in APPEARANCE_ONLY, "benchmark_seeds": benchmark_seed_range(k)}
            for k in ALL_KNOBS],
        "question_types": list(QTYPES) + ["ratio (deceptive charts only, automatic)"],
        "models": [
            *([{"id": "mock", "mode": "simulated", "available": True}] if mock_enabled() else []),
            {"id": "replay", "mode": "replayed", "available": True,
             "note": "recorded real Gemini answers; only for benchmark seeds"},
            {"id": "gemini", "mode": "live", "available": live_gemini_enabled(),
             "requires_access_code": bool(os.environ.get("DIALBENCH_LIVE_CODE")), "missing": live_missing()}],
        "limits": {"seed": [0, SEED_MAX], "compare_levels_max": 5},
        "engine_version": ENGINE_VERSION,
    }


def benchmark_seed_range(knob: str) -> list[int]:
    base = 1000 * (SEED_INDEX[knob] + 1)
    return [base, base + 29]

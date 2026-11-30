"""generate -> verify -> run -> repro. Files live under one output directory."""

from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

import statistics

from dialbench.knobs import APPEARANCE_ONLY, DECEPTIVE, KNOBS, LEVELS, SEED_INDEX, make_task
from dialbench.mock import mock_reply
from dialbench.normalize import score
from dialbench.questions import make_question, question_for_verifier
from dialbench.render import render
from dialbench.spec import make_spec
from dialbench.verify import MARGIN_FRACTION, agrees, axis_span, verify_task

SCALES = {"smoke": 50, "slice": 200, "full": 1710}
AGREEMENT_TARGET = 0.99
REJECTION_CAP = 0.15
DEGRADED_FLOOR = 0.95  # below this, a level is tagged task-limited
KNOB_BASES = 30


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n")


def _read_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def generate(out: Path, count: int, seed0: int = 0) -> list[dict]:
    (out / "images").mkdir(parents=True, exist_ok=True)
    rows = []
    for i in range(count):
        seed = seed0 + i
        spec = make_spec(seed)
        q = make_question(spec)
        png, sidecar = render(spec)
        task_id = hashlib.sha256((spec.canonical_json() + json.dumps(q, sort_keys=True)).encode()).hexdigest()[:16]
        rel = f"images/{task_id}.png"
        (out / rel).write_bytes(png)
        rows.append({"task_id": task_id, "seed": seed, "spec": spec.to_dict(), "question": q,
                     "sidecar": sidecar, "image": rel})
    _write_jsonl(out / "tasks.jsonl", rows)
    with open(out / "config.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"suite": "slice", "seed0": seed0, "count": count}, f)
    return rows


def _knob_rows(args: tuple) -> list[dict]:
    """All levels of one (knob, base); writes the images. Top-level so a process pool can run it."""
    out, knob, base_seed = args
    rows = []
    for level in range(len(LEVELS[knob])):
        made = make_task(knob, level, base_seed)
        spec, q, meta = made["spec"], made["question"], made["knob"]
        png, sidecar = render(spec)
        key = spec.canonical_json() + json.dumps(q, sort_keys=True) + json.dumps(meta, sort_keys=True)
        task_id = hashlib.sha256(key.encode()).hexdigest()[:16]
        (out / f"images/{task_id}.png").write_bytes(png)
        row = {"task_id": task_id, "seed": base_seed, "spec": spec.to_dict(), "question": q, "knob": meta,
               "sidecar": sidecar, "image": f"images/{task_id}.png"}
        if knob in APPEARANCE_ONLY:
            twin_png, twin_sidecar = render(spec, clean=True)
            (out / f"twins/{task_id}.png").write_bytes(twin_png)
            row["twin"] = {"image": f"twins/{task_id}.png", "sidecar": twin_sidecar}
        rows.append(row)
    return rows


def generate_knobs(out: Path, bases: int = KNOB_BASES, seed0: int = 0, workers: int | None = None,
                   suite: str = "knobs") -> list[dict]:
    """Every knob, every level, `bases` paired bases per knob. Appearance-only knobs also get a clean twin."""
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "twins").mkdir(parents=True, exist_ok=True)
    knobs = DECEPTIVE if suite == "deceptive" else KNOBS
    jobs = [(out, knob, seed0 + 1000 * (SEED_INDEX[knob] + 1) + b) for knob in knobs for b in range(bases)]
    workers = workers if workers is not None else min(8, os.cpu_count() or 1)
    if workers > 1 and len(jobs) > 4:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            rows = [r for chunk in ex.map(_knob_rows, jobs, chunksize=4) for r in chunk]  # map keeps job order
    else:
        rows = [r for j in jobs for r in _knob_rows(j)]
    _write_jsonl(out / "tasks.jsonl", rows)
    with open(out / "config.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump({"suite": suite, "seed0": seed0, "bases": bases}, f)
    return rows


def _load_image(path: Path) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(path.read_bytes())).convert("RGB"))


def _agree_for(q: dict, res, sidecar: dict):
    if res.status == "dropped":
        return None
    if res.status == "axis_mismatch":
        return False
    return bool(agrees(q, res.answer, q["answer"], axis_span(sidecar)))


def verify_all(out: Path) -> dict:
    tasks = _read_jsonl(out / "tasks.jsonl")
    outcomes, rejections = [], []
    for t in tasks:
        q = t["question"]
        qv = question_for_verifier(q)
        shown = _load_image(out / t["image"])
        twin = t.get("twin")
        if twin:  # appearance-only knob: gate on the clean twin, then check the degraded render separately
            res = verify_task(_load_image(out / twin["image"]), twin["sidecar"], qv)
            gate_sidecar = twin["sidecar"]
            deg = verify_task(shown, t["sidecar"], qv, tolerant=True)
            deg_agree = bool(_agree_for(q, deg, t["sidecar"]))  # no answer counts against readability
        else:
            res = verify_task(shown, t["sidecar"], qv)
            gate_sidecar = t["sidecar"]
            deg_agree = None
        agree = _agree_for(q, res, gate_sidecar)
        if deg_agree is None:
            deg_agree = bool(agree)
        rec = {"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
               "status": res.status, "reason": res.reason, "agree": agree,
               "answer": res.answer, "recovered": res.recovered}
        if "knob" in t:
            rec["knob"], rec["level"] = t["knob"]["name"], t["knob"]["level"]
            rec["base"], rec["degraded_agree"] = t["knob"]["base"], deg_agree
            rec["margin_px"] = None if res.margin_px is None else round(res.margin_px, 2)
        outcomes.append(rec)
        if res.status == "dropped" or agree is False:
            rejections.append({**rec, "seed": t["seed"], "spec_answer": q["answer"]})
    _write_jsonl(out / "verification.jsonl", outcomes)
    _write_jsonl(out / "rejections.jsonl", rejections)

    metrics = compute_metrics(outcomes)
    canonical = []
    for t, o in zip(tasks, outcomes):
        rec = {"spec": t["spec"], "question": t["question"],
               "outcome": {k: o[k] for k in ("status", "reason", "agree", "answer", "recovered")}}
        if "knob" in t:
            rec["knob"] = {k: t["knob"][k] for k in ("name", "level", "value", "base")}
            rec["outcome"]["degraded_agree"] = o["degraded_agree"]
        canonical.append(json.dumps(rec, sort_keys=True, separators=(",", ":")))
    manifest = {"schema_version": 1, "tasks_sha256": hashlib.sha256("\n".join(canonical).encode()).hexdigest(),
                "n_tasks": len(tasks), "metrics": metrics}
    with open(out / "manifest.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
    return manifest


def level_stats(outcomes: list[dict], image_height: int = 600) -> dict:
    """Per (knob, level): generated, dropped, disagreements, agreement, rejection, degraded-render agreement,
    median pixel margin and the task-limited tag (degraded agreement under 95%, or median margin under the gate)."""
    gate_px = MARGIN_FRACTION * image_height
    groups: dict = defaultdict(list)
    for o in outcomes:
        if "knob" in o:
            groups[(o["knob"], o["level"])].append(o)
    stats: dict = {}
    for (knob, level), g in sorted(groups.items()):
        gen = len(g)
        dropped = sum(o["status"] == "dropped" for o in g)
        dis = sum(o["agree"] is False for o in g)
        answered = gen - dropped
        margins = [o["margin_px"] for o in g if o.get("margin_px") is not None and o["status"] == "ok"]
        deg = sum(o["degraded_agree"] for o in g) / gen
        med = statistics.median(margins) if margins else None
        stats.setdefault(knob, {})[str(level)] = {
            "generated": gen, "dropped": dropped, "disagreements": dis,
            "agreement": (answered - dis) / answered if answered else 0.0,
            "rejection_rate": dropped / gen, "degraded_agreement": deg, "median_margin_px": med,
            "task_limited": bool(deg < DEGRADED_FLOOR or (med is not None and med < gate_px)),
        }
    return stats


def pair_stats(outcomes: list[dict]) -> dict:
    """Paired design: each level is paired with its level-0 task on the same base. A pair is usable only if
    both members were kept (verified and agreeing); the excluded count is reported."""
    by_base: dict = defaultdict(dict)
    for o in outcomes:
        if "knob" in o:
            by_base[(o["knob"], o["base"])][o["level"]] = o

    def kept(x) -> bool:
        return x is not None and x["status"] == "ok" and x["agree"] is True

    out: dict = {}
    for (knob, _), levels in by_base.items():
        ref = levels.get(0)
        for level, o in levels.items():
            if level == 0:
                continue
            cell = out.setdefault(knob, {}).setdefault(str(level), {"pairs": 0, "usable": 0, "excluded": 0})
            cell["pairs"] += 1
            cell["usable" if kept(ref) and kept(o) else "excluded"] += 1
    return {k: dict(sorted(v.items())) for k, v in out.items()}


def compute_metrics(outcomes: list[dict]) -> dict:
    generated = len(outcomes)
    dropped = sum(o["status"] == "dropped" for o in outcomes)
    disagree = sum(o["agree"] is False for o in outcomes)
    answered = generated - dropped
    by_n: dict = defaultdict(lambda: {"generated": 0, "dropped": 0, "disagree": 0})
    by_q: dict = defaultdict(lambda: {"generated": 0, "dropped": 0, "disagree": 0})
    for o in outcomes:
        for bucket in (by_n[str(o["n"])], by_q[o["qtype"]]):
            bucket["generated"] += 1
            bucket["dropped"] += o["status"] == "dropped"
            bucket["disagree"] += o["agree"] is False
    return {
        "generated": generated, "dropped": dropped, "answered": answered, "disagreements": disagree,
        "agreement": (answered - disagree) / answered if answered else 0.0,
        "itt_agreement": (answered - disagree) / generated if generated else 0.0,
        "rejection_rate": dropped / generated if generated else 0.0,
        "by_n_categories": dict(sorted(by_n.items())), "by_question_type": dict(sorted(by_q.items())),
        "by_knob_level": level_stats(outcomes), "pairs": pair_stats(outcomes),
    }


def gates_pass(metrics: dict) -> bool:
    """Overall targets plus the per-level cap: one knob level cannot hide a large drop."""
    levels_ok = all(c["rejection_rate"] <= REJECTION_CAP and c["agreement"] >= AGREEMENT_TARGET
                    for knob in metrics.get("by_knob_level", {}).values() for c in knob.values())
    return metrics["agreement"] >= AGREEMENT_TARGET and metrics["rejection_rate"] <= REJECTION_CAP and levels_ok


def run_model(out: Path, model: str) -> dict:
    if model != "mock":
        raise ValueError("only the mock model exists in Step 1")
    tasks = {t["task_id"]: t for t in _read_jsonl(out / "tasks.jsonl")}
    verification = _read_jsonl(out / "verification.jsonl")
    results = []
    for v in verification:
        if v["status"] != "ok" or v["agree"] is not True:
            continue
        t = tasks[v["task_id"]]
        q = t["question"]
        reply = mock_reply(t)
        verdict = score(q, q["answer"], reply, t["spec"]["labels"], axis_span(t["sidecar"]))
        rec = {"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
               "model": model, "verdict": verdict}
        if "knob" in t:
            rec["knob_level"] = f"{t['knob']['name']}:{t['knob']['level']}"
        results.append(rec)
    _write_jsonl(out / "results.jsonl", results)

    def table(key: str) -> dict:
        agg: dict = defaultdict(lambda: [0, 0])
        for r in results:
            agg[str(r[key])][0] += r["verdict"] == "correct"
            agg[str(r[key])][1] += 1
        return {k: (c, n) for k, (c, n) in sorted(agg.items())}

    out = {"evaluated": len(results), "by_question_type": table("qtype"), "by_n_categories": table("n"),
           "unparseable": sum(r["verdict"] == "unparseable" for r in results), "by_knob_level": {}}
    if any("knob_level" in r for r in results):
        out["by_knob_level"] = table("knob_level")
    return out


def repro(out: Path) -> tuple[bool, str, str]:
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    recorded = json.loads((out / "manifest.json").read_text(encoding="utf-8"))["tasks_sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp_out = Path(tmp)
        if cfg.get("suite") in ("knobs", "deceptive"):
            generate_knobs(tmp_out, cfg["bases"], cfg["seed0"], suite=cfg["suite"])
        else:
            generate(tmp_out, cfg["count"], cfg["seed0"])
        fresh = verify_all(tmp_out)["tasks_sha256"]
    return fresh == recorded, recorded, fresh

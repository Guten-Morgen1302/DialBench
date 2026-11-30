"""generate -> verify -> run -> repro. Files live under one output directory."""

from __future__ import annotations

import hashlib
import io
import json
import tempfile
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

from dialbench.mock import mock_reply
from dialbench.normalize import score
from dialbench.questions import make_question, question_for_verifier
from dialbench.render import render
from dialbench.spec import make_spec
from dialbench.verify import agrees, axis_span, verify_task

SCALES = {"smoke": 50, "slice": 200, "full": 1710}
AGREEMENT_TARGET = 0.99
REJECTION_CAP = 0.15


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
        json.dump({"seed0": seed0, "count": count}, f)
    return rows


def _load_image(path: Path) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(path.read_bytes())).convert("RGB"))


def verify_all(out: Path) -> dict:
    tasks = _read_jsonl(out / "tasks.jsonl")
    outcomes, rejections = [], []
    for t in tasks:
        arr = _load_image(out / t["image"])
        q = t["question"]
        res = verify_task(arr, t["sidecar"], question_for_verifier(q))
        span = axis_span(t["sidecar"])
        if res.status == "dropped":
            agree = None
        elif res.status == "axis_mismatch":
            agree = False
        else:
            agree = bool(agrees(q, res.answer, q["answer"], span))
        rec = {"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
               "status": res.status, "reason": res.reason, "agree": agree,
               "answer": res.answer, "recovered": res.recovered}
        outcomes.append(rec)
        if res.status == "dropped" or agree is False:
            rejections.append({**rec, "seed": t["seed"], "spec_answer": q["answer"]})
    _write_jsonl(out / "verification.jsonl", outcomes)
    _write_jsonl(out / "rejections.jsonl", rejections)

    metrics = compute_metrics(outcomes)
    canonical = [json.dumps({"spec": t["spec"], "question": t["question"],
                             "outcome": {k: o[k] for k in ("status", "reason", "agree", "answer", "recovered")}},
                            sort_keys=True, separators=(",", ":"))
                 for t, o in zip(tasks, outcomes)]
    manifest = {"schema_version": 1, "tasks_sha256": hashlib.sha256("\n".join(canonical).encode()).hexdigest(),
                "n_tasks": len(tasks), "metrics": metrics}
    with open(out / "manifest.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(manifest, f, indent=2, sort_keys=True)
    return manifest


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
    }


def gates_pass(metrics: dict) -> bool:
    return metrics["agreement"] >= AGREEMENT_TARGET and metrics["rejection_rate"] <= REJECTION_CAP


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
        results.append({"task_id": t["task_id"], "qtype": q["qtype"], "n": len(t["spec"]["labels"]),
                        "model": model, "verdict": verdict})
    _write_jsonl(out / "results.jsonl", results)

    def table(key: str) -> dict:
        agg: dict = defaultdict(lambda: [0, 0])
        for r in results:
            agg[str(r[key])][0] += r["verdict"] == "correct"
            agg[str(r[key])][1] += 1
        return {k: (c, n) for k, (c, n) in sorted(agg.items())}

    return {"evaluated": len(results), "by_question_type": table("qtype"), "by_n_categories": table("n"),
            "unparseable": sum(r["verdict"] == "unparseable" for r in results)}


def repro(out: Path) -> tuple[bool, str, str]:
    cfg = json.loads((out / "config.json").read_text(encoding="utf-8"))
    recorded = json.loads((out / "manifest.json").read_text(encoding="utf-8"))["tasks_sha256"]
    with tempfile.TemporaryDirectory() as tmp:
        tmp_out = Path(tmp)
        generate(tmp_out, cfg["count"], cfg["seed0"])
        fresh = verify_all(tmp_out)["tasks_sha256"]
    return fresh == recorded, recorded, fresh

"""Paired analysis of model results: each knob level against its level-0 task on the same base.

Exact two-sided McNemar test on the discordant pairs, Holm correction across every testable cell of one model.
A cell with fewer than MIN_DISCORDANT discordant pairs cannot reach p < 0.05 and is labelled "not testable at this n".
"""

from __future__ import annotations

import json
from math import comb
from pathlib import Path

SCORED = ("correct", "wrong")
MIN_DISCORDANT = 6  # with 5 discordant pairs the smallest possible two-sided exact p is 0.0625
ALPHA = 0.05
NOT_TESTABLE = "not testable at this n"
RESULT_FILES = {"mock": "results.jsonl", "gemini": "results_gemini.jsonl"}


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p from the discordant counts (b: ref right, level wrong; c: ref wrong, level right)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(comb(n, k) for k in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


def holm(pvalues: list[float]) -> list[float]:
    order = sorted(range(len(pvalues)), key=lambda i: pvalues[i])
    adj, running = [0.0] * len(pvalues), 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(pvalues) - rank) * pvalues[i]))
        adj[i] = running
    return adj


def _read(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def collect(dirs: list[Path]) -> dict:
    """model -> {(knob, level, base): verdict} plus the task and reply lookup used by the report."""
    models: dict = {}
    tasks: dict = {}
    for d in dirs:
        by_id = {t["task_id"]: t for t in _read(d / "tasks.jsonl") if "knob" in t}
        for t in by_id.values():
            tasks[(t["knob"]["name"], t["knob"]["level"], t["knob"]["base"])] = {**t, "dir": str(d)}
        for model, fname in RESULT_FILES.items():
            path = d / fname
            if not path.exists():
                continue
            for r in _read(path):
                t = by_id.get(r["task_id"])
                if t is None:
                    continue
                k = (t["knob"]["name"], t["knob"]["level"], t["knob"]["base"])
                models.setdefault(model, {})[k] = {"verdict": r["verdict"], "reply": r.get("reply", "")}
    return {"models": models, "tasks": tasks}


def analyze_model(verdicts: dict) -> dict:
    """Per (knob, level): accuracy, paired counts, McNemar and Holm. Level 0 rows carry accuracy only."""
    cells: dict = {}
    knobs = sorted({k for k, _, _ in verdicts})
    for knob in knobs:
        levels = sorted({lv for k, lv, _ in verdicts if k == knob})
        bases = sorted({b for k, _, b in verdicts if k == knob})
        for lv in levels:
            scored = [verdicts[(knob, lv, b)]["verdict"] for b in bases if (knob, lv, b) in verdicts]
            ok = sum(v == "correct" for v in scored)
            n = sum(v in SCORED for v in scored)
            cell = {"knob": knob, "level": lv, "n": n, "correct": ok, "accuracy": ok / n if n else None,
                    "excluded": len(scored) - n, "b": None, "c": None, "pairs": None, "p": None, "p_holm": None,
                    "status": "reference" if lv == 0 else "pending", "diff": None}
            if lv > 0:
                b_ = c_ = pairs = 0
                for base in bases:
                    r, x = verdicts.get((knob, 0, base)), verdicts.get((knob, lv, base))
                    if not r or not x or r["verdict"] not in SCORED or x["verdict"] not in SCORED:
                        continue
                    pairs += 1
                    b_ += r["verdict"] == "correct" and x["verdict"] == "wrong"
                    c_ += r["verdict"] == "wrong" and x["verdict"] == "correct"
                cell.update(pairs=pairs, b=b_, c=c_)
                ref = cells[(knob, 0)]
                if ref["accuracy"] is not None and cell["accuracy"] is not None:
                    cell["diff"] = cell["accuracy"] - ref["accuracy"]
                if b_ + c_ >= MIN_DISCORDANT:
                    cell["p"] = mcnemar_exact(b_, c_)
                else:
                    cell["status"] = NOT_TESTABLE
            cells[(knob, lv)] = cell
    testable = [k for k, c in cells.items() if c["p"] is not None]
    for key, adj in zip(testable, holm([cells[k]["p"] for k in testable])):
        c = cells[key]
        c["p_holm"] = adj
        if adj < ALPHA:
            c["status"] = "significant drop" if c["diff"] is not None and c["diff"] < 0 else "significant gain"
        else:
            c["status"] = "no significant change"
    return cells


def first_significant_drop(cells: dict, knob: str):
    drops = sorted(lv for (k, lv), c in cells.items() if k == knob and c["status"] == "significant drop")
    return drops[0] if drops else None


def headline(model: str, cells: dict) -> str:
    dec = {lv: c for (k, lv), c in cells.items() if k == "deception" and lv > 0}
    if dec:
        pairs = sum(c["pairs"] or 0 for c in dec.values())
        ref = cells[("deception", 0)]["accuracy"]
        mean = sum((c["accuracy"] or 0) * (c["pairs"] or 0) for c in dec.values()) / max(1, pairs)
        gap = (ref - mean) * 100
        sig = [c for c in dec.values() if c["status"] == "significant drop"]
        if sig:
            return f"On the same data, {model} is {gap:.1f} points less accurate on deceptive charts than on honest ones (n={pairs} pairs)."
        return f"No significant honest-vs-deceptive gap for {model} (honest {ref:.0%}, deceptive {mean:.0%}, n={pairs} pairs)."
    return f"No deceptive family was run for {model}."

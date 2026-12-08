"""Historical benchmark results, derived at request time from dialbench_web/data/benchmark.json."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from dialbench.analyze import analyze_model, first_significant_drop, headline
from dialbench.knobs import LEVELS
from dialbench.questions import question_for_verifier  # noqa: F401  (kept for parity with the engine imports)

from dialbench_web import service

DATA = Path(__file__).parent / "data" / "benchmark.json"
ORDER = ["category_count", "value_gap", "color_similarity", "clutter", "axis_mode", "deception"]


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def replay_index() -> dict:
    d = load()
    return {t["task_id"]: {"reply": t["reply"], "verdict": t["verdict"], "model": d["model"],
                           "input_tokens": t["input_tokens"], "output_tokens": t["output_tokens"]} for t in d["tasks"]}


def benchmark_ids() -> set:
    return set(replay_index())


@lru_cache(maxsize=32)
def plan(n: int, source: str = "recorded", knobs: tuple = tuple(ORDER), seed0: int = 0) -> list[dict]:
    """A deterministic list of tasks. `recorded`: round-robin over the (knob, level) cells of the recorded benchmark.
    `fresh`: new tasks that were never run before, cycling (knob, level) starting at seed0 + i."""
    if source == "fresh":
        cells = [(k, lv) for k in knobs for lv in range(len(LEVELS[k]))]
        return [{"knob": cells[i % len(cells)][0], "level": cells[i % len(cells)][1], "seed": seed0 + i, "qtype": "auto"}
                for i in range(n)]
    cells_: dict = {}
    for t in load()["tasks"]:
        if t["knob"] in knobs:
            cells_.setdefault((t["knob"], t["level"]), []).append(t)
    keys = sorted(cells_, key=lambda k: (ORDER.index(k[0]), k[1]))
    out, i = [], 0
    while len(out) < n and keys:
        for k in keys:
            if len(out) < n and i < len(cells_[k]):
                t = cells_[k][i]
                out.append({"knob": t["knob"], "level": t["level"], "seed": t["base"], "qtype": "auto"})
        i += 1
    return out


@lru_cache(maxsize=1)
def summary() -> dict:
    d = load()
    verdicts = {(t["knob"], t["level"], t["base"]): {"verdict": t["verdict"], "reply": t["reply"]} for t in d["tasks"]}
    cells = analyze_model(verdicts)
    out_cells = []
    for (knob, lv), c in sorted(cells.items(), key=lambda kv: (ORDER.index(kv[0][0]), kv[0][1])):
        out_cells.append({**c, "level_label": service.level_label(knob, lv), "value": LEVELS[knob][lv]})
    scored = [t for t in d["tasks"] if t["verdict"] in ("correct", "wrong")]
    correct = sum(t["verdict"] == "correct" for t in scored)
    per_knob = {}
    for knob in ORDER:
        ks = [t for t in scored if t["knob"] == knob]
        per_knob[knob] = {"scored": len(ks), "correct": sum(t["verdict"] == "correct" for t in ks),
                          "first_significant_drop": first_significant_drop(cells, knob)}
    failures = []
    for t in d["tasks"]:
        if t["verdict"] == "wrong" and len(failures) < 40:
            task = service.make_full_task(t["knob"], t["level"], t["base"])
            failures.append({"knob": t["knob"], "level": t["level"], "level_label": service.level_label(t["knob"], t["level"]),
                             "seed": t["base"], "question": service.display_question(task["question"]),
                             "truth": task["question"]["answer"], "reply": t["reply"][-400:]})
    in_tok = sum(t["input_tokens"] for t in d["tasks"])
    out_tok = sum(t["output_tokens"] for t in d["tasks"])
    p = d["prices_per_mtok"]
    return {
        "kind": "historical", "model": d["model"], "temperature": d["temperature"], "max_tokens": d["max_tokens"],
        "tasks": len(d["tasks"]), "scored": len(scored), "correct": correct, "wrong": len(scored) - correct,
        "unscored": len(d["tasks"]) - len(scored), "accuracy": correct / len(scored) if scored else None,
        "per_knob": per_knob, "cells": out_cells, "headline": headline(d["model"], cells),
        "failures": failures, "manifests": d["manifests"], "evidence": d["evidence"],
        "tokens": {"input": in_tok, "output": out_tok},
        "estimated_cost_usd": (in_tok * p["input"] + out_tok * p["output"]) / 1e6,
        "cost_note": "Estimated from token counts at owner-supplied prices ($0.75 / $3.75 per million tokens through 2026-12-31).",
        "method": "Exact McNemar test per knob level against level 0 on the same chart, Holm-corrected; cells with fewer "
                  "than 6 discordant pairs are 'not testable at this n'.",
    }

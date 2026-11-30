"""Mock model: no network, deterministic, and accuracy that falls as charts get busier."""

from __future__ import annotations

import random

from dialbench.spec import derive_seed


def p_correct(n_categories: int) -> float:
    return max(0.3, 0.97 - 0.06 * (n_categories - 3))


def p_for_task(task: dict) -> float:
    k = task.get("knob")
    if not k:
        return p_correct(len(task["spec"]["labels"]))
    lvl = k["level"]
    if k["name"] == "category_count":
        return p_correct(k["value"])
    if k["name"] == "axis_mode":
        return 0.97 if k["value"] == "zero" else 0.80
    return max(0.1, 0.97 - {"value_gap": 0.09, "color_similarity": 0.07, "clutter": 0.06, "deception": 0.3}[k["name"]] * lvl)


def mock_reply(task: dict) -> str:
    rng = random.Random(derive_seed(task["seed"], "mock"))  # same draw for every level of one base: nested errors
    q = task["question"]
    truth = q["answer"]
    right = rng.random() < p_for_task(task)
    if q["qtype"] == "ratio":
        visual = (task.get("knob") or {}).get("visual_ratio", truth)
        value = truth * (1 + rng.uniform(-0.01, 0.01)) if right else visual * (1 + rng.uniform(-0.01, 0.01))
        return f"Comparing the bars, about {value:.2f} times.\nANSWER: {value:.2f}"
    if q["qtype"] == "read_value":
        value = truth * (1 + rng.uniform(-0.005, 0.005)) if right else truth * (1 + rng.choice([-1, 1]) * rng.uniform(0.12, 0.4))
        return f"Reading the bar against the axis, it is about {value:.1f}.\nANSWER: {value:.1f}"
    labels = task["spec"]["labels"]
    if right:
        pick = truth
    else:
        pool = [lab for lab in labels if lab != truth]
        if q["qtype"] == "compare_two":
            pool = [lab for lab in (q["a"], q["b"]) if lab != truth]
        pick = rng.choice(pool)
    return f"Looking at the chart, I think it is {pick}.\nANSWER: {pick}"

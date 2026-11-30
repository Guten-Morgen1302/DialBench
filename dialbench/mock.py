"""Mock model: no network, deterministic, and accuracy that falls as charts get busier."""

from __future__ import annotations

import random

from dialbench.spec import derive_seed


def p_correct(n_categories: int) -> float:
    return max(0.3, 0.97 - 0.06 * (n_categories - 3))


def mock_reply(task: dict) -> str:
    n = len(task["spec"]["labels"])
    rng = random.Random(derive_seed(task["seed"], "mock"))
    q = task["question"]
    truth = q["answer"]
    right = rng.random() < p_correct(n)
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

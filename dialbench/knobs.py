"""Difficulty knobs. Each knob has five ordered levels (axis mode has two categories). Every level of a task
shares one BASE (seed, labels, base values, question) with its reference level and differs only in the knob.

Pair invariants (checked by tests):
- category_count: the first 3 categories and their values are identical at every level; added values stay below
  the existing second-largest, so argmax / compare / read answers on the shared categories never change.
- value_gap: only the second-largest value is rescaled (order preserved); all other values are identical.
- color_similarity, clutter, axis_mode: the data are untouched.
"""

from __future__ import annotations

import random

from dialbench.color import adjacent_delta_es, similar_palette
from dialbench.questions import build_question
from dialbench.spec import V_MIN, WORDS, SceneSpec, derive_seed, make_style

ORDERED = ("category_count", "value_gap", "color_similarity", "clutter")
KNOBS = ORDERED + ("axis_mode",)
LEVELS = {
    "category_count": [3, 5, 8, 11, 15],
    "value_gap": [0.40, 0.25, 0.15, 0.08, 0.04],  # share of the max value
    "color_similarity": [40, 25, 15, 8, 5],  # CIEDE2000 between adjacent bars
    "clutter": [0, 1, 2, 4, 6],  # distractor series; gridlines on from level 2
    "axis_mode": ["zero", "truncated"],
}
APPEARANCE_ONLY = {"color_similarity", "clutter"}  # verified on a clean twin, degraded render checked separately
FIXED_N = 6
BASE_N = 3


def _labels(seed: int, n: int) -> list[str]:
    return random.Random(derive_seed(seed, "labels")).sample(WORDS, 15)[:n]


def _perm(seed: int, n: int) -> list[int]:
    p = list(range(n))
    random.Random(derive_seed(seed, "perm")).shuffle(p)
    return p


def count_values(seed: int, n: int, vmin: float = V_MIN, top2_range=(0.5, 0.85)) -> list[float]:
    """Values for n categories. The first BASE_N (shuffled) are the base; extras sit below the second-largest."""
    rng = random.Random(derive_seed(seed, "base_values"))
    top1 = round(rng.uniform(75, 100), 1)
    top2 = round(top1 * rng.uniform(*top2_range), 1)
    third = round(rng.uniform(vmin, 0.95 * top2), 1)
    base = [top1, top2, third]
    order = _perm(seed, BASE_N)
    out = [base[i] for i in order]
    for j in range(BASE_N, n):
        out.append(round(random.Random(derive_seed(seed, f"extra{j}")).uniform(vmin, 0.95 * top2), 1))
    return out


def gap_values(seed: int, gap: float, n: int = FIXED_N) -> list[float]:
    """Top value T fixed, second value = T * (1 - gap), everything else below 0.55 T (so level order never flips)."""
    rng = random.Random(derive_seed(seed, "gap_values"))
    top1 = round(rng.uniform(75, 100), 1)
    vals = [top1, round(top1 * (1 - gap), 1)]
    for j in range(n - 2):
        vals.append(round(random.Random(derive_seed(seed, f"gap_other{j}")).uniform(V_MIN, 0.55 * top1), 1))
    order = _perm(seed, n)
    return [vals[i] for i in order]


def _question(seed: int, labels: list[str], values: list[float], base_n: int, gap_knob: bool = False) -> dict:
    qt = ("argmax", "read_value", "compare_two")[derive_seed(seed, "qtype") % 3]
    if gap_knob:
        qt = "argmax" if qt == "read_value" else qt
        if qt == "compare_two":
            top = sorted(range(len(values)), key=lambda i: -values[i])  # levels never reorder the top two
            return build_question(qt, labels, values, a=labels[top[0]], b=labels[top[1]])
        return build_question(qt, labels, values)
    if qt == "argmax":
        return build_question(qt, labels, values)
    if qt == "read_value":
        return build_question(qt, labels, values, label=labels[derive_seed(seed, "pick") % base_n])
    i = derive_seed(seed, "pick_a") % base_n
    j = derive_seed(seed, "pick_b") % (base_n - 1)
    j += j >= i
    return build_question(qt, labels, values, a=labels[i], b=labels[j])


def make_task(knob: str, level: int, base_seed: int) -> dict:
    """Spec, question and knob metadata for one (knob, level, base). Level indexes LEVELS[knob]."""
    value = LEVELS[knob][level]
    meta = {"name": knob, "level": level, "value": value, "base": base_seed}
    style: tuple = ()
    if knob == "category_count":
        n = value
        labels, values = _labels(base_seed, n), count_values(base_seed, n)
        q = _question(base_seed, labels, values, BASE_N)
    elif knob == "value_gap":
        n = FIXED_N
        labels, values = _labels(base_seed, n), gap_values(base_seed, value, n)
        # the top-two positions are level-independent, so recompute the question from the level-0 ordering
        ref = gap_values(base_seed, LEVELS["value_gap"][0], n)
        q = _question(base_seed, labels, ref, n, gap_knob=True)
        q = build_question(q["qtype"], labels, values, label=q.get("label"), a=q.get("a"), b=q.get("b"))
    else:
        n = FIXED_N
        labels = _labels(base_seed, n)
        if knob == "axis_mode":
            values = count_values(base_seed, n, vmin=35.0, top2_range=(0.6, 0.85))
            style = make_style(axis_mode=value)
        else:
            values = count_values(base_seed, n)
            if knob == "color_similarity":
                pal = similar_palette(n, value)
                es = adjacent_delta_es(pal)
                meta["realized_delta_e"] = [round(min(es), 2), round(max(es), 2)]
                style = make_style(colors=pal, legend=True)
            else:
                style = make_style(clutter=value, gridlines=level >= 1)
        q = _question(base_seed, labels, values, n)
    spec = SceneSpec("bar", tuple(labels), tuple(values), base_seed, style)
    return {"spec": spec, "question": q, "knob": meta}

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
from dialbench.render import y_scale
from dialbench.spec import V_MIN, WORDS, SceneSpec, derive_seed, make_style

ORDERED = ("category_count", "value_gap", "color_similarity", "clutter")
KNOBS = ORDERED + ("axis_mode",)
DECEPTIVE = ("deception",)  # the deceptive-bar family: its own suite so the knob-suite manifest stays unchanged
SEED_INDEX = {**{k: i for i, k in enumerate(KNOBS)}, "deception": 5}
LEVELS = {
    "category_count": [3, 5, 8, 11, 15],
    "value_gap": [0.40, 0.25, 0.15, 0.08, 0.04],  # share of the max value
    "color_similarity": [40, 25, 15, 8, 5],  # CIEDE2000 between adjacent bars
    "clutter": [0, 1, 2, 4, 6],  # distractor series; gridlines on from level 2
    "axis_mode": ["zero", "truncated"],
    "deception": ["honest", "truncated", "strongly_truncated"],  # axis starts at 0, then near 0.75x and 0.92x the smaller asked bar (rounded down to a tick)
}
DECEPTION_FRAC = {1: 0.75, 2: 0.92}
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


def deception_values(seed: int, n: int = FIXED_N) -> tuple[list[float], int, int]:
    """Values where one asked pair (big, small) has an honest ratio of 1.2 to 1.6 and every other bar sits between
    them, so the smallest bar is always one of the asked pair. Deterministic retries guarantee the two truncated
    levels start at different ticks and the mild level already overstates the ratio by at least 20%.
    Returns (values, index_of_big, index_of_small)."""
    for attempt in range(50):
        rng = random.Random(derive_seed(seed, f"deception_values{attempt}"))
        big = round(rng.uniform(70, 100), 1)
        small = round(big / rng.uniform(1.2, 1.6), 1)
        vals = [big, small] + [round(random.Random(derive_seed(seed, f"dec{attempt}_{j}")).uniform(small + 1, big - 1), 1)
                               for j in range(n - 2)]
        los = [y_scale(big, small, True, DECEPTION_FRAC[lvl])[0] for lvl in (1, 2)]
        mild = (big - los[0]) / (small - los[0])
        if los[0] < los[1] and mild >= 1.2 * big / small:
            order = _perm(seed, n)
            return [vals[i] for i in order], order.index(0), order.index(1)
    raise RuntimeError(f"no usable deception values for seed {seed}")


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
    elif knob == "deception":
        n = FIXED_N
        labels = _labels(base_seed, n)
        values, i_big, i_small = deception_values(base_seed, n)
        q = build_question("ratio", labels, values, a=labels[i_big], b=labels[i_small])
        if level == 0:
            style = make_style(axis_mode="zero")
            lo = 0.0
        else:
            style = make_style(axis_mode="truncated", trunc_frac=DECEPTION_FRAC[level])
            lo = y_scale(max(values), min(values), True, DECEPTION_FRAC[level])[0]
        meta["visual_ratio"] = round((values[i_big] - lo) / (values[i_small] - lo), 4)  # what the bar heights suggest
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
    spec = SceneSpec("deceptive_bar" if knob == "deception" else "bar", tuple(labels), tuple(values), base_seed, style)
    return {"spec": spec, "question": q, "knob": meta}

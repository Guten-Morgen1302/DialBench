"""Pixel verifier: re-derives an answer from the image alone.

It sees the image, the renderer sidecar (axis tick values and positions, bar boxes and colors) and the
question, never the spec's values or the answer. A pixel-only cross-check (detected axis ticks and bar
baseline) guards against the renderer and sidecar sharing a bug.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

MARGIN_FRACTION = 0.0075  # ambiguity gate: 0.75% of the chart height
TICK_MATCH_PX = 1.5
BASELINE_TOL_PX = 1.5


@dataclass
class VerifyResult:
    status: str  # "ok" | "dropped" | "axis_mismatch"
    reason: str | None = None
    answer: object = None
    recovered: list = field(default_factory=list)
    margin_px: float | None = None


def detect_axis(arr: np.ndarray):
    """Find the left spine, the y tick rows and the bottom spine from pixels alone.

    Returns (spine_col, tick_rows, (spine_top_row, spine_bottom_row)); spine_col is None when no axis is found.
    """
    h, w = arr.shape[:2]
    if h < 50 or w < 50:
        return None, [], None
    dark = arr.mean(axis=2) < 80
    cols = dark.sum(axis=0)
    xs = int(np.argmax(cols[: w // 2]))
    if xs < 6 or cols[xs] < 0.4 * h:
        return None, [], None
    rows = np.nonzero(dark[:, xs - 4])[0]
    ticks, start = [], None
    for k, r in enumerate(rows):
        if start is None:
            start = r
        if k + 1 == len(rows) or rows[k + 1] != r + 1:
            ticks.append((start + r) / 2)  # row index (not edge) of the tick line center
            start = None
    row_sums = dark[:, xs + 5:].sum(axis=1)
    base_rows = np.nonzero(row_sums > 0.5 * (w - xs))[0]
    base = (int(base_rows[0]), int(base_rows[-1])) if len(base_rows) else None
    return xs, ticks, base


def _bar_extent(arr: np.ndarray, bar: dict, tolerant: bool = False):
    """Top and bottom row of a bar. Strict mode needs a perfectly clean, contiguous bar. Tolerant mode (the
    degraded-image check) accepts thin lines and markers crossing the bar, but only if the bar is still mostly there."""
    x0, x1 = bar["x0"], bar["x1"]
    w = x1 - x0
    xs = np.arange(int(x0 + 0.3 * w), int(x1 - 0.3 * w) + 1)
    if len(xs) == 0:
        return None
    region = arr[:, xs, :].astype(int)
    frac = (np.abs(region - np.array(bar["color"])).sum(axis=2) <= 12).mean(axis=1)
    rows = np.nonzero(frac >= (0.5 if tolerant else 0.99))[0]
    if len(rows) < 3:
        return None
    span = rows[-1] - rows[0] + 1
    if (len(rows) < 0.85 * span) if tolerant else (span != len(rows)):
        return None
    return int(rows[0]), int(rows[-1])


def verify_task(arr: np.ndarray, sidecar: dict, question: dict, tolerant: bool = False) -> VerifyResult:
    h = arr.shape[0]
    ticks = sidecar["axis"]["ticks"]
    t0 = min(ticks, key=lambda t: t["value"])  # lowest tick: zero, or the start of a truncated axis
    t1 = max(ticks, key=lambda t: t["value"])

    # pixel-only cross-check of the axis
    xs, rows, base = detect_axis(arr)
    if xs is None or len(rows) < 2 or base is None:
        return VerifyResult("axis_mismatch", "no_axis_detected")
    for t in ticks:
        if not any(abs(r - t["y_px"]) <= TICK_MATCH_PX for r in rows):
            return VerifyResult("axis_mismatch", "tick_mismatch")
    zero_row = min(rows, key=lambda r: abs(r - t0["y_px"]))
    if not (base[0] - BASELINE_TOL_PX <= zero_row <= base[1] + BASELINE_TOL_PX):
        return VerifyResult("axis_mismatch", "zero_tick_off_baseline")

    def value_at(top_row: float) -> float:
        return t0["value"] + (t0["y_px"] - top_row) * (t1["value"] - t0["value"]) / (t0["y_px"] - t1["y_px"])

    recovered, heights = {}, {}
    for bar in sidecar["bars"]:
        ext = _bar_extent(arr, bar, tolerant)
        if ext is None:
            return VerifyResult("dropped", "unseparable")
        top, bottom = ext
        if not (base[0] - BASELINE_TOL_PX <= bottom <= base[1]):
            return VerifyResult("axis_mismatch", "bar_off_baseline")
        recovered[bar["label"]] = value_at(top)
        heights[bar["label"]] = (bottom + 1) - top
    margin = MARGIN_FRACTION * h
    rec_list = [round(recovered[b["label"]], 2) for b in sidecar["bars"]]

    qt = question["qtype"]
    if qt == "argmax":
        ranked = sorted(heights, key=lambda k: heights[k], reverse=True)
        gap = heights[ranked[0]] - heights[ranked[1]]
        if gap < margin:
            return VerifyResult("dropped", "ambiguity", recovered=rec_list, margin_px=gap)
        return VerifyResult("ok", answer=ranked[0], recovered=rec_list, margin_px=gap)
    if qt == "read_value":
        return VerifyResult("ok", answer=round(recovered[question["label"]], 2), recovered=rec_list)
    a, b = question["a"], question["b"]
    if qt == "ratio":  # from recovered DATA values (axis calibration), never from pixel-height ratios
        return VerifyResult("ok", answer=round(recovered[a] / recovered[b], 4), recovered=rec_list)
    gap = abs(heights[a] - heights[b])
    if gap < margin:
        return VerifyResult("dropped", "ambiguity", recovered=rec_list, margin_px=gap)
    return VerifyResult("ok", answer=a if heights[a] > heights[b] else b, recovered=rec_list, margin_px=gap)


def axis_span(sidecar: dict) -> float:
    vals = [t["value"] for t in sidecar["axis"]["ticks"]]
    return max(vals) - min(vals)


def numeric_tolerance(truth: float, span: float) -> float:
    return max(0.02 * abs(truth), 0.005 * span)


def ratio_tolerance(truth: float) -> float:
    return max(0.05 * abs(truth), 0.05)


def agrees(question: dict, verifier_answer, truth, span: float) -> bool:
    if question["qtype"] == "ratio":
        return abs(float(verifier_answer) - float(truth)) <= ratio_tolerance(float(truth))
    if question["qtype"] == "read_value":
        return abs(float(verifier_answer) - float(truth)) <= numeric_tolerance(float(truth), span)
    return verifier_answer == truth

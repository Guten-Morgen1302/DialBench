"""Deterministic bar-chart renderer. Emits the PNG plus a sidecar of axis calibration and bar hints.

Style options (all optional, from spec.style): axis_mode ('zero' | 'truncated'), legend (bool: colour legend
instead of x labels), colors (per-bar RGB), clutter (number of distractor series), gridlines (bool).
`clean=True` renders the verifier's clean twin: same geometry, max-contrast palette, no clutter, no gridlines.
"""

from __future__ import annotations

import io
import math
import random

import matplotlib

matplotlib.use("Agg")
import numpy as np  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from PIL import Image  # noqa: E402

from dialbench.spec import SceneSpec, derive_seed  # noqa: E402

W, H = 800, 600
AXES_RECT = [0.10, 0.12, 0.87, 0.82]
PALETTE = [
    (31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40), (148, 103, 189),
    (140, 86, 75), (227, 119, 194), (23, 190, 207), (188, 189, 34), (174, 199, 232),
    (255, 187, 120), (152, 223, 138), (255, 152, 150), (197, 176, 213), (196, 156, 148),
]
TICK_LEN_PX = 8
DISTRACTOR_COLORS = [(110, 110, 110), (150, 120, 90), (90, 130, 150), (140, 140, 100), (120, 100, 140), (100, 140, 120)]


def nice_step(x: float) -> float:
    exp = math.floor(math.log10(x))
    f = x / 10**exp
    nf = 1 if f <= 1 else 2 if f <= 2 else 5 if f <= 5 else 10
    return nf * 10**exp


def y_scale(vmax: float, vmin: float = 0.0, truncated: bool = False, frac: float = 0.8) -> tuple[float, float, float]:
    """Return (ymin, ymax, step). Truncated axes start at a nice value below `frac` * the smallest bar."""
    top = vmax * 1.12
    if not truncated:
        step = nice_step(top / 5)
        return 0.0, math.ceil(top / step) * step, step
    lo = frac * vmin
    step = nice_step((top - lo) / 5)
    return math.floor(lo / step) * step, math.ceil(top / step) * step, step


def render(spec: SceneSpec, clean: bool = False, fault_tick_shift_px: float = 0.0, fault_sidecar_shift_px: float = 0.0):
    """Return (png_bytes, sidecar). The fault arguments exist only for the fault-injection tests."""
    n = spec.n
    style = spec.style_dict()
    truncated = style.get("axis_mode", "zero") == "truncated"
    legend = bool(style.get("legend", False))
    colors = list(PALETTE[:n]) if clean or "colors" not in style else [tuple(c) for c in style["colors"]]
    clutter = 0 if clean else int(style.get("clutter", 0))
    gridlines = False if clean else bool(style.get("gridlines", False))
    ymin, ymax, step = y_scale(max(spec.values), min(spec.values), truncated, float(style.get("trunc_frac", 0.8)))

    fig = Figure(figsize=(W / 100, H / 100), dpi=100, facecolor="white")
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes(AXES_RECT)
    ax.bar(range(n), spec.values, width=0.7, color=[tuple(c / 255 for c in col) for col in colors],
           linewidth=0, antialiased=False, zorder=2)
    ax.set_ylim(ymin, ymax)
    ax.set_xlim(-0.6, n - 0.4)
    ticks = [round(ymin + step * k, 6) for k in range(int(round((ymax - ymin) / step)) + 1)]
    ax.set_yticks(ticks)
    if gridlines:
        ax.set_axisbelow(True)
        ax.yaxis.grid(True, color=(0.85, 0.85, 0.85), linewidth=0.8)
    for j in range(clutter):  # distractor series drawn over the bars
        rng = random.Random(derive_seed(spec.seed, f"distractor{j}"))
        ys = [ymin + rng.uniform(0.15, 0.95) * (ymax - ymin) for _ in range(n)]
        col = tuple(c / 255 for c in DISTRACTOR_COLORS[j % len(DISTRACTOR_COLORS)])
        ax.plot(range(n), ys, color=col, linewidth=1.4, alpha=0.9, zorder=3, marker="o", markersize=3)
    ax.set_xticks(range(n))
    if legend:
        ax.set_xticklabels([])
        ax.tick_params(axis="x", length=0)
        fig.legend(handles=[Patch(facecolor=tuple(c / 255 for c in colors[i]), label=spec.labels[i]) for i in range(n)],
                   loc="lower center", ncol=min(n, 8), frameon=False, fontsize=10, bbox_to_anchor=(0.5, 0.0))
    else:
        rotate = n > 6
        ax.set_xticklabels(spec.labels, fontsize=11 if n <= 11 else 9, rotation=30 if rotate else 0,
                           ha="right" if rotate else "center")
        ax.tick_params(axis="x", length=4)
    ax.tick_params(axis="y", length=0, labelsize=10)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(1.0)
        ax.spines[side].set_antialiased(False)

    canvas.draw()
    bbox = ax.get_window_extent()
    x_left = float(bbox.x0)
    tick_rows = []
    for v in ticks:
        y_disp = float(ax.transData.transform((0, v))[1]) + fault_tick_shift_px
        fig.add_artist(Line2D([(x_left - TICK_LEN_PX) / W, x_left / W], [y_disp / H, y_disp / H],
                              transform=fig.transFigure, color="black", linewidth=0.72,
                              antialiased=False, solid_capstyle="butt"))
        tick_rows.append({"value": v, "y_px": round(H - y_disp + fault_sidecar_shift_px, 3)})
    canvas.draw()

    renderer = canvas.get_renderer()
    bars = []
    for i, patch in enumerate(ax.patches):
        bb = patch.get_window_extent(renderer)
        bars.append({"index": i, "label": spec.labels[i], "x0": round(float(bb.x0), 3),
                     "x1": round(float(bb.x1), 3), "color": list(colors[i])})
    arr = np.asarray(canvas.buffer_rgba())[:, :, :3].copy()
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    sidecar = {
        "width": W, "height": H,
        "axis": {"scale": "linear", "ticks": tick_rows, "truncated": truncated},
        "bars": bars,
    }
    return buf.getvalue(), sidecar

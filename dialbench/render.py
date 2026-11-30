"""Deterministic bar-chart renderer. Emits the PNG plus a sidecar of axis calibration and bar hints."""

from __future__ import annotations

import io
import math

import matplotlib

matplotlib.use("Agg")
import numpy as np  # noqa: E402
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from PIL import Image  # noqa: E402

from dialbench.spec import SceneSpec  # noqa: E402

W, H = 800, 600
AXES_RECT = [0.10, 0.12, 0.87, 0.82]
PALETTE = [
    (31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40), (148, 103, 189),
    (140, 86, 75), (227, 119, 194), (23, 190, 207),
]
TICK_LEN_PX = 8


def nice_step(x: float) -> float:
    exp = math.floor(math.log10(x))
    f = x / 10**exp
    nf = 1 if f <= 1 else 2 if f <= 2 else 5 if f <= 5 else 10
    return nf * 10**exp


def y_scale(vmax: float) -> tuple[float, float]:
    target = vmax * 1.12
    step = nice_step(target / 5)
    return math.ceil(target / step) * step, step


def render(spec: SceneSpec, fault_tick_shift_px: float = 0.0, fault_sidecar_shift_px: float = 0.0):
    """Return (png_bytes, sidecar). The fault arguments exist only for the fault-injection tests."""
    n = spec.n
    ymax, step = y_scale(max(spec.values))
    fig = Figure(figsize=(W / 100, H / 100), dpi=100, facecolor="white")
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes(AXES_RECT)
    colors = [PALETTE[i % len(PALETTE)] for i in range(n)]
    ax.bar(range(n), spec.values, width=0.7, color=[tuple(c / 255 for c in col) for col in colors],
           linewidth=0, antialiased=False)
    ax.set_ylim(0, ymax)
    ax.set_xlim(-0.6, n - 0.4)
    ticks = [round(step * k, 6) for k in range(int(round(ymax / step)) + 1)]
    ax.set_yticks(ticks)
    ax.set_xticks(range(n))
    rotate = n > 6
    ax.set_xticklabels(spec.labels, fontsize=11, rotation=30 if rotate else 0, ha="right" if rotate else "center")
    ax.tick_params(axis="y", length=0, labelsize=10)
    ax.tick_params(axis="x", length=4)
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
        "axis": {"scale": "linear", "ticks": tick_rows},
        "bars": bars,
    }
    return buf.getvalue(), sidecar

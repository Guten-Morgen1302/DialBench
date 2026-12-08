"""Drawing kit for the PDF report: fonts, text sanitising, equations, charts and custom flowables.

Nothing here knows about DialBench semantics; report.py feeds it values taken from the execution trace.
"""

from __future__ import annotations

import io
import os
import re
from functools import lru_cache
from pathlib import Path

from matplotlib.figure import Figure
from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Image, Paragraph, Table, TableStyle

FONT_DIR = Path(__file__).parent / "fonts"

# palette: black and yellow brand, with green/red reserved for verdicts
Y = colors.HexColor("#FFD600")
K = colors.HexColor("#0B0B0B")
INK = colors.HexColor("#1A1A1A")
GREY = colors.HexColor("#5A5A55")
LINE = colors.HexColor("#D9D9D2")
PANEL = colors.HexColor("#F5F4EE")
OK = colors.HexColor("#1B8A3A")
BAD = colors.HexColor("#C62828")
WARN = colors.HexColor("#B26A00")
HEX_Y, HEX_K, HEX_OK, HEX_BAD, HEX_GREY = "#FFD600", "#0B0B0B", "#1B8A3A", "#C62828", "#5A5A55"

PAGE_W = 210 * mm
MARGIN_X = 16 * mm
CONTENT_W = PAGE_W - 2 * MARGIN_X


# ---------------------------------------------------------------- fonts and text
def register_fonts() -> None:
    have = set(pdfmetrics.getRegisteredFontNames())
    for name, file in (("Inter", "Inter-Regular"), ("Inter-SemiBold", "Inter-SemiBold"), ("Inter-Bold", "Inter-Bold"),
                       ("Mono", "JetBrainsMono-Regular"), ("Mono-Bold", "JetBrainsMono-Bold")):
        if name not in have:
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / f"{file}.ttf")))
    pdfmetrics.registerFontFamily("Inter", normal="Inter", bold="Inter-Bold", italic="Inter", boldItalic="Inter-Bold")
    pdfmetrics.registerFontFamily("Mono", normal="Mono", bold="Mono-Bold", italic="Mono", boldItalic="Mono-Bold")


register_fonts()
_OK = set(pdfmetrics.getFont("Mono").face.charToGlyph) & set(pdfmetrics.getFont("Inter").face.charToGlyph)
_MAP = {"→": "->", "←": "<-", "≥": ">=", "≤": "<=", "≈": "~", "✓": "OK", "✗": "x",
        "…": "...", "−": "-", "‑": "-", " ": " ", "≠": "!=", "̂": "", "τ": "tau",
        "∈": "in", "∑": "sum", "−": "-"}
_SECRET_RE = re.compile(r"(AIza[0-9A-Za-z_\-]{30,}|AQ\.[0-9A-Za-z_\-]{30,}|sk-[0-9A-Za-z]{20,})")


def redact(s: str) -> str:
    """Strip anything that looks like a credential, and the configured secrets themselves."""
    for k in ("GEMINI_API_KEY", "DIALBENCH_LIVE_CODE", "DIALBENCH_SECRET"):
        v = os.environ.get(k, "")
        if len(v) >= 6:
            s = s.replace(v, "[redacted]")
    return _SECRET_RE.sub("[redacted]", s)


def clean(s) -> str:
    s = "" if s is None else str(s)
    out = []
    for ch in redact(s):
        for c in _MAP.get(ch, ch):
            out.append(c if (c in "\n\t" or ord(c) in _OK) else "?")
    return "".join(out)


def esc(s) -> str:
    return clean(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fm(x, d: int = 2, unit: str = "") -> str:
    """Compact number formatting. Non-numbers pass through; None becomes n/a."""
    if x is None:
        return "n/a"
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, (int, float)):
        t = f"{x:.{d}f}"
        if "." in t:
            t = t.rstrip("0").rstrip(".")
        return t + unit
    return str(x)


# ---------------------------------------------------------------- styles
def _ps(name, font="Inter", size=8.6, lead=None, color=INK, **kw) -> ParagraphStyle:
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=lead or size * 1.42, textColor=color, **kw)


ST = {
    "body": _ps("body", size=8.6, lead=12.4, spaceAfter=3.2),
    "small": _ps("small", size=7.2, lead=10, color=GREY),
    "h2": _ps("h2", "Inter-Bold", 10.6, 14, K, spaceBefore=7, spaceAfter=3.5),
    "h3": _ps("h3", "Inter-SemiBold", 8.8, 12, K, spaceBefore=5, spaceAfter=2.5),
    "cell": _ps("cell", size=7.4, lead=9.6),
    "cellb": _ps("cellb", "Inter-SemiBold", 7.4, 9.6),
    "cellh": _ps("cellh", "Inter-Bold", 7, 9, Y),
    "cellm": _ps("cellm", "Mono", 6.6, 8.6),
    "mono": _ps("mono", "Mono", 6.7, 8.5, INK),
    "log": _ps("log", "Mono", 5.7, 7.2, INK),
    "lab": _ps("lab", "Inter-SemiBold", 6.8, 9, GREY),
    "mval": _ps("mval", "Inter-Bold", 16, 19, K),
    "mlab": _ps("mlab", "Inter-SemiBold", 6.6, 8.4, GREY),
    "cover_k": _ps("cover_k", "Mono-Bold", 54, 56, Y),
    "cover_t": _ps("cover_t", "Inter-Bold", 19, 24, colors.white),
    "cover_s": _ps("cover_s", "Inter", 10.5, 15, colors.HexColor("#D6D6D0")),
    "cover_l": _ps("cover_l", "Mono", 6.8, 9, colors.HexColor("#9A9A92")),
    "cover_v": _ps("cover_v", "Mono-Bold", 8, 10.5, colors.white),
}


def P(text, style="body") -> Paragraph:
    return Paragraph(esc(text), ST[style] if isinstance(style, str) else style)


def R(markup, style="body") -> Paragraph:
    """Paragraph from markup that the caller has already escaped."""
    return Paragraph(markup, ST[style] if isinstance(style, str) else style)


def badge(label: str, bg=HEX_K, fg=HEX_Y) -> str:
    return f'<span backColor="{bg}" color="{fg}">&nbsp;{esc(label)}&nbsp;</span>'


def verdict_badge(v) -> str:
    v = (v or "").lower()
    if v == "correct":
        return badge("CORRECT", HEX_OK, "#FFFFFF")
    if v in ("wrong", "unparseable", "truncated"):
        return badge(v.upper(), HEX_BAD, "#FFFFFF")
    return badge((v or "NOT SCORED").upper(), "#8A8A82", "#FFFFFF")


# ---------------------------------------------------------------- flowables
class SectionHead(Flowable):
    """Numbered section header: black tab with the section number, title and a yellow rule."""

    def __init__(self, num: str, title: str):
        super().__init__()
        self.num, self.title = num, clean(title)
        self.toc = (f"{num} {self.title}", 0)
        self.keepWithNext = True

    def wrap(self, aw, ah):
        self.w = aw
        return aw, 13 * mm

    def draw(self):
        c = self.canv
        c.setFillColor(K)
        c.rect(0, 2.2 * mm, 13 * mm, 8.4 * mm, stroke=0, fill=1)
        c.setFillColor(Y)
        c.setFont("Mono-Bold", 11)
        c.drawCentredString(6.5 * mm, 4.7 * mm, self.num)
        c.setFillColor(K)
        c.setFont("Inter-Bold", 15)
        c.drawString(16.5 * mm, 4.4 * mm, self.title)
        c.setStrokeColor(Y)
        c.setLineWidth(1.8)
        c.line(0, 0.8 * mm, self.w, 0.8 * mm)


class PipelineDiagram(Flowable):
    """INPUT -> ... -> REPORT as nine boxes with the measured duration and status of each stage."""

    def __init__(self, stages: list[tuple[str, str, float | None]]):
        super().__init__()
        self.stages = stages

    def wrap(self, aw, ah):
        self.w = aw
        return aw, 27 * mm

    def draw(self):
        c = self.canv
        n = len(self.stages)
        gap = 3.2 * mm
        bw = (self.w - gap * (n - 1)) / n
        for i, (name, status, dur) in enumerate(self.stages):
            x = i * (bw + gap)
            c.setFillColor(K)
            c.roundRect(x, 4 * mm, bw, 20 * mm, 1.4 * mm, stroke=0, fill=1)
            c.setFillColor(Y)
            c.rect(x, 21 * mm, bw, 3 * mm, stroke=0, fill=1)
            c.setFillColor(K)
            c.setFont("Mono-Bold", 5.4)
            c.drawCentredString(x + bw / 2, 22 * mm, f"{i + 1:02d}")
            c.setFillColor(Y)
            c.setFont("Mono-Bold", 5.6 if len(name) > 7 else 6.4)
            c.drawCentredString(x + bw / 2, 16.4 * mm, name)
            c.setFillColor(colors.white)
            c.setFont("Mono", 6)
            c.drawCentredString(x + bw / 2, 11.6 * mm, "n/a" if dur is None else f"{dur:.1f} ms")
            col = {"done": OK, "failed": BAD}.get(status, colors.HexColor("#8A8A82"))
            c.setFillColor(col)
            c.circle(x + bw / 2 - 5.6 * mm, 7.1 * mm, 0.9 * mm, stroke=0, fill=1)
            c.setFillColor(colors.HexColor("#D6D6D0"))
            c.setFont("Mono", 5.2)
            c.drawString(x + bw / 2 - 3.9 * mm, 6.4 * mm, status.upper()[:7])
            if i < n - 1:
                c.setStrokeColor(Y)
                c.setLineWidth(1.2)
                c.line(x + bw + 0.4 * mm, 14 * mm, x + bw + gap - 0.4 * mm, 14 * mm)
                c.setFillColor(Y)
                p = c.beginPath()
                p.moveTo(x + bw + gap - 0.4 * mm, 14 * mm)
                p.lineTo(x + bw + gap - 1.5 * mm, 15 * mm)
                p.lineTo(x + bw + gap - 1.5 * mm, 13 * mm)
                p.close()
                c.drawPath(p, stroke=0, fill=1)
        c.setFillColor(GREY)
        c.setFont("Inter", 6)
        c.drawString(0, 0.6 * mm, "Durations are wall-clock measurements from this run's trace; green = done, red = failed, grey = skipped.")


class ChartImage(Flowable):
    """The chart exactly as the engine rendered it (original pixels, no resampling beyond PDF scaling)."""

    def __init__(self, png: bytes, width: float, px_w: int, px_h: int):
        super().__init__()
        self.reader, self.width, self.px_w, self.px_h = ImageReader(io.BytesIO(png)), width, px_w, px_h
        self.height = width * px_h / px_w

    def wrap(self, aw, ah):
        return self.width, self.height

    def draw(self):
        self.canv.drawImage(self.reader, 0, 0, self.width, self.height, mask="auto")
        self.canv.setStrokeColor(LINE)
        self.canv.setLineWidth(0.5)
        self.canv.rect(0, 0, self.width, self.height, stroke=1, fill=0)


class OverlayImage(ChartImage):
    """The same chart with the verifier's measurements drawn as vector graphics from the trace's coordinates."""

    def __init__(self, png, width, px_w, px_h, axis: dict | None, bars: list[dict]):
        super().__init__(png, width, px_w, px_h)
        self.axis, self.bars = axis or {}, bars or []

    def draw(self):
        super().draw()
        c, s, H = self.canv, self.width / self.px_w, self.px_h
        X = lambda x: x * s  # noqa: E731
        Yp = lambda y: (H - y) * s  # noqa: E731
        ax = self.axis
        spine = ax.get("spine_column")
        if ax.get("baseline_rows") and spine is not None:
            by = (ax["baseline_rows"][0] + ax["baseline_rows"][1]) / 2 + 0.5
            c.setStrokeColor(OK)
            c.setLineWidth(1.1)
            c.setDash(3, 2)
            c.line(X(spine), Yp(by), X(self.px_w - 40), Yp(by))
            c.setDash()
        if spine is not None:
            c.setStrokeColor(colors.HexColor("#1565C0"))
            c.setLineWidth(1.1)
            c.line(X(spine), 0, X(spine), self.height)
        for t in ax.get("ticks", []):
            y = t.get("detected_y")
            if y is None or spine is None:
                continue
            c.setStrokeColor(colors.HexColor("#D81B60"))
            c.setLineWidth(1.3)
            c.line(X(spine - 14), Yp(y), X(spine), Yp(y))
            c.setFillColor(colors.HexColor("#D81B60"))
            c.setFont("Mono", 3.6)
            c.drawString(X(spine) + 0.6, Yp(y) + 0.8, f"y={y:g}")
        for b in self.bars:
            top, bot = b.get("top"), b.get("bottom")
            if top is None or bot is None:
                continue
            x0, x1 = b["x0"], b["x1"]
            c.setFillColor(Y, alpha=0.14)
            c.setStrokeColor(K)
            c.setLineWidth(0.9)
            c.rect(X(x0), Yp(bot + 1), X(x1 - x0), (bot + 1 - top) * s, stroke=1, fill=1)
            c.setFillColor(K, alpha=1)
            c.setStrokeColor(K)
            c.setLineWidth(0.6)
            c.setDash(2, 1.5)
            if spine is not None:
                c.line(X(spine), Yp(top), X(x1), Yp(top))
            c.setDash()
            lab = f"h={b.get('height_px')}px"
            rec = b.get("recovered")
            c.setFillColor(K)
            c.setFont("Mono-Bold", 3.9)
            tw = pdfmetrics.stringWidth(lab, "Mono-Bold", 3.9)
            cx = X((x0 + x1) / 2)
            ly = Yp(top) + 1.6
            c.setFillColor(Y, alpha=0.95)
            c.rect(cx - tw / 2 - 0.8, ly - 0.7, tw + 1.6, 5.2 if rec is not None else 4.6, stroke=0, fill=1)
            c.setFillColor(K, alpha=1)
            c.drawCentredString(cx, ly + (1.7 if rec is not None else 0.2), lab)
            if rec is not None:
                c.setFont("Mono", 3.6)
                c.drawCentredString(cx, ly - 0.1, f"v={rec:g}")


class LegendRow(Flowable):
    def wrap(self, aw, ah):
        self.w = aw
        return aw, 4.6 * mm

    def draw(self):
        c, x = self.canv, 0
        for col, label in ((colors.HexColor("#1565C0"), "axis spine"), (colors.HexColor("#D81B60"), "tick (detected row)"),
                           (OK, "baseline"), (Y, "bar bounding box, top line, height h and recovered value v")):
            c.setFillColor(col)
            c.rect(x, 1.2 * mm, 3 * mm, 2 * mm, stroke=0, fill=1)
            c.setFillColor(GREY)
            c.setFont("Inter", 6.2)
            c.drawString(x + 4 * mm, 1.4 * mm, label)
            x += 4 * mm + pdfmetrics.stringWidth(label, "Inter", 6.2) + 5 * mm


# ---------------------------------------------------------------- equations (matplotlib mathtext, rendered to PNG at 300 dpi)
@lru_cache(maxsize=512)
def _tex_png(tex: str, size: float) -> tuple[bytes, int, int]:
    fig = Figure(figsize=(0.1, 0.1), dpi=300)
    fig.text(0, 0, f"${tex}$", fontsize=size, math_fontfamily="cm", color="#111111")
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=300, bbox_inches="tight", pad_inches=0.03, transparent=True)
    data = buf.getvalue()
    with PILImage.open(io.BytesIO(data)) as im:
        return data, im.width, im.height


def tex_flowable(tex: str, size: float = 11.5, max_w: float = CONTENT_W - 8 * mm) -> Image:
    try:
        data, w, h = _tex_png(tex, size)
    except Exception:  # noqa: BLE001  an unparseable expression degrades to its source text, never a blank
        data, w, h = _tex_png(r"\mathrm{(equation\ not\ renderable)}", size)
    wpt, hpt = w / 300 * 72, h / 300 * 72
    if wpt > max_w:
        hpt, wpt = hpt * max_w / wpt, max_w
    img = Image(io.BytesIO(data), width=wpt, height=hpt)
    img.hAlign = "LEFT"
    return img


# ---------------------------------------------------------------- charts (matplotlib, black and yellow)
CH = {"y": "#FFD600", "k": "#0B0B0B", "g": "#1B8A3A", "r": "#C62828", "grey": "#8A8A82", "light": "#E6E6DF"}


def _fig(w_mm: float, h_mm: float) -> Figure:
    return Figure(figsize=(w_mm / 25.4, h_mm / 25.4), dpi=220, layout="constrained", facecolor="white")


def _ax(fig: Figure, title: str, xlabel: str = "", ylabel: str = ""):
    ax = fig.add_subplot(111)
    ax.set_title(title, fontsize=8.5, fontweight="bold", loc="left", color=CH["k"])
    ax.set_xlabel(xlabel, fontsize=7, color=CH["k"])
    ax.set_ylabel(ylabel, fontsize=7, color=CH["k"])
    ax.tick_params(labelsize=6.5, colors=CH["k"], length=2.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(CH["k"])
        ax.spines[s].set_linewidth(0.7)
    ax.grid(axis="y", color=CH["light"], linewidth=0.6)
    ax.set_axisbelow(True)
    return ax


def chart_png(fig: Figure) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220)
    return buf.getvalue()


def chart_flowable(fig: Figure, width: float) -> Image:
    w_in, h_in = fig.get_size_inches()
    img = Image(io.BytesIO(chart_png(fig)), width=width, height=width * h_in / w_in)
    img.hAlign = "LEFT"
    return img


def bar_chart(title: str, labels: list[str], values: list[float], ylabel: str = "", ylim=None, annot: list[str] | None = None,
              horizontal: bool = False, colors_: list[str] | None = None, w=86, h=58) -> Figure:
    fig = _fig(w, h)
    ax = _ax(fig, title, "" if not horizontal else ylabel, ylabel if not horizontal else "")
    cols = colors_ or [CH["y"]] * len(values)
    if horizontal:
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=CH["light"], linewidth=0.6)
        bars = ax.barh(range(len(values)), values, color=cols, edgecolor=CH["k"], linewidth=0.6)
        ax.set_yticks(range(len(values)), labels)
        ax.invert_yaxis()
        for b, a in zip(bars, annot or [fm(v, 1) for v in values]):
            ax.text(b.get_width(), b.get_y() + b.get_height() / 2, " " + a, va="center", fontsize=6, color=CH["k"])
        if values:
            ax.set_xlim(0, max(values) * 1.28 or 1)
    else:
        bars = ax.bar(range(len(values)), values, color=cols, edgecolor=CH["k"], linewidth=0.6)
        ax.set_xticks(range(len(values)), labels, rotation=0 if len(labels) <= 6 else 30, ha="center" if len(labels) <= 6 else "right")
        for b, a in zip(bars, annot or [fm(v, 1) for v in values]):
            ax.text(b.get_x() + b.get_width() / 2, b.get_height(), a, ha="center", va="bottom", fontsize=6, color=CH["k"])
        if ylim:
            ax.set_ylim(*ylim)
    return fig


def hist_chart(title: str, data: list[float], xlabel: str, bins: int = 12, w=86, h=58) -> Figure:
    fig = _fig(w, h)
    ax = _ax(fig, title, xlabel, "count")
    ax.hist(data, bins=bins, color=CH["y"], edgecolor=CH["k"], linewidth=0.6)
    return fig


def line_chart(title: str, xs: list[float], ys: list[float], xlabel: str, ylabel: str, w=86, h=58) -> Figure:
    fig = _fig(w, h)
    ax = _ax(fig, title, xlabel, ylabel)
    ax.plot(xs, ys, color=CH["k"], linewidth=1.2, marker="o", markersize=2.6, markerfacecolor=CH["y"], markeredgecolor=CH["k"])
    ax.set_ylim(0, 105)
    return fig


def stacked_chart(title: str, labels: list[str], series: list[tuple[str, list[float], str]], ylabel: str, w=86, h=58) -> Figure:
    fig = _fig(w, h)
    ax = _ax(fig, title, "", ylabel)
    bottom = [0.0] * len(labels)
    for name, vals, col in series:
        ax.bar(range(len(labels)), vals, bottom=bottom, label=name, color=col, edgecolor=CH["k"], linewidth=0.5)
        bottom = [b + v for b, v in zip(bottom, vals)]
    ax.set_xticks(range(len(labels)), labels, rotation=0 if len(labels) <= 5 else 30, ha="center" if len(labels) <= 5 else "right")
    ax.legend(fontsize=5.8, frameon=False, loc="upper right")
    return fig


# ---------------------------------------------------------------- tables
def data_table(rows: list[list], col_w: list[float], header: bool = True, zebra: bool = True, align_right: tuple = (),
               extra: list | None = None) -> Table:
    t = Table(rows, colWidths=col_w, repeatRows=1 if header else 0, splitByRow=1)
    st = [("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 3.2), ("RIGHTPADDING", (0, 0), (-1, -1), 3.2),
          ("TOPPADDING", (0, 0), (-1, -1), 2.4), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.4),
          ("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), K), ("LINEBELOW", (0, 0), (-1, 0), 1.4, Y)]
    if zebra:
        st += [("ROWBACKGROUNDS", (0, 1 if header else 0), (-1, -1), [colors.white, PANEL])]
    for ci in align_right:
        st.append(("ALIGN", (ci, 0), (ci, -1), "RIGHT"))
    t.setStyle(TableStyle(st + (extra or [])))
    return t


def kv_table(pairs: list[tuple[str, object]], label_w: float = 42 * mm, mono_vals: bool = False) -> Table:
    rows = [[P(k, "lab"), v if isinstance(v, Flowable) or isinstance(v, Paragraph) else P(v, "cellm" if mono_vals else "cell")]
            for k, v in pairs]
    t = Table(rows, colWidths=[label_w, CONTENT_W - label_w], splitByRow=1)
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.3, LINE),
                           ("TOPPADDING", (0, 0), (-1, -1), 2.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.6),
                           ("LEFTPADDING", (0, 0), (-1, -1), 3), ("LINEBEFORE", (0, 0), (0, -1), 1.6, Y)]))
    return t


def metric_blocks(items: list[tuple[str, str]], cols: int = 4) -> Table:
    cw = CONTENT_W / cols
    rows, row = [], []
    for label, value in items:
        row.append([P(value, "mval"), P(label, "mlab")])
        if len(row) == cols:
            rows.append(row)
            row = []
    if row:
        rows.append(row + [""] * (cols - len(row)))
    t = Table(rows, colWidths=[cw] * cols)
    st = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, -1), PANEL),
          ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
          ("LINEAFTER", (0, 0), (-2, -1), 3, colors.white), ("LINEBELOW", (0, 0), (-1, -1), 3, colors.white)]
    for r in range(len(rows)):
        for ci in range(cols):
            if rows[r][ci] != "":
                st.append(("LINEABOVE", (ci, r), (ci, r), 2.2, Y))
    t.setStyle(TableStyle(st))
    return t

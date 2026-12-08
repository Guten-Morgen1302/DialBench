"""PDF benchmark report. Built only from execution data the browser already collected (trace events):
no chart is regenerated and no model is called. Every number, image and log line comes from those events."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import textwrap
import zlib
from datetime import datetime, timezone
from importlib import metadata

from PIL import Image as PILImage
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Frame, KeepTogether, NextPageTemplate, PageBreak,
                                PageTemplate, Paragraph, Preformatted, Spacer, Table, TableStyle)

from dialbench_web import service
from dialbench_web.report_kit import (CONTENT_W, GREY, HEX_BAD, HEX_GREY, HEX_K, HEX_OK, BAD, K, LINE, MARGIN_X, OK, PANEL, ST, WARN, Y,
                                      ChartImage, LegendRow, OverlayImage, PipelineDiagram, SectionHead, P, R, badge, bar_chart,
                                      chart_flowable, clean, data_table, esc, fm, hist_chart, kv_table, line_chart, metric_blocks,
                                      stacked_chart, tex_flowable, verdict_badge)
from reportlab.lib import colors
from reportlab.lib.units import mm

SITE = "https://dialbench.vercel.app"
REPO = "https://github.com/Guten-Morgen1302/DialBench"
GHCR = "ghcr.io/guten-morgen1302/dialbench"
GHCR_DIGEST = ("sha256:d92ffc2c48bbea5bf7e5a85303b0ddb506900889ace1cc3256288e0a8ce1d301", "2026-12-08")
STAGES = ["INPUT", "SEED", "SPEC", "DIFFICULTY", "RENDER", "VERIFY", "MODEL", "SCORE", "REPORT"]
KNOB_NAME = {"category_count": "Category count", "value_gap": "Value gap", "color_similarity": "Color similarity",
             "clutter": "Visual clutter", "axis_mode": "Axis mode", "deception": "Deception"}
MODE_LABEL = {"gemini": "LIVE (real Gemini inference)", "replay": "RECORDED (historical Gemini responses, not live)",
              "human": "HUMAN (manual answer)", "none": "VERIFY-ONLY (no model)", "mock": "SIMULATED (automated tests only)"}
MODE_SHORT = {"gemini": "LIVE", "replay": "RECORDED", "human": "HUMAN", "none": "VERIFY-ONLY", "mock": "SIMULATED"}

MAX_TASKS, MAX_EVENTS, MAX_IMG_TOTAL, MAX_IMG = 150, 3000, 3_400_000, 700_000
MAX_FEATURED, MAX_FAIL_DETAIL, MAX_TRACE = 6, 8, 8


class ReportError(ValueError):
    pass


# ================================================================ parsing the collected trace
def _num(x):
    return float(x) if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def _decode_png(url) -> bytes | None:
    if not isinstance(url, str) or not url.startswith("data:image/png;base64,"):
        return None
    try:
        raw = base64.b64decode(url.split(",", 1)[1], validate=False)
    except Exception:  # noqa: BLE001
        return None
    return raw if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) <= MAX_IMG else None


def _task(i: int, events: list) -> dict:
    t = {"i": i, "start": None, "done": None, "summary": None, "verification": None, "chart": None, "axis": None, "bars": [],
         "logs": [], "stage": {}, "mode": None, "epoch": None, "run_id": None, "png": None, "png_size": None}
    for e in events[:MAX_EVENTS]:
        if not isinstance(e, dict):
            continue
        ty = e.get("type")
        t["run_id"] = t["run_id"] or e.get("run_id")
        if ty == "start":
            t["start"] = t["start"] or e
            t["mode"] = t["mode"] or e.get("mode")
            t["epoch"] = t["epoch"] or _num(e.get("epoch_ms"))
        elif ty == "log":
            t["logs"].append(e)
        elif ty == "stage" and e.get("stage") in STAGES:
            s = t["stage"].setdefault(e["stage"], {})
            if e.get("status") == "running":
                s["t_start"] = e.get("t_ms")
            else:
                s.update(status=e.get("status"), duration_ms=_num(e.get("duration_ms")), note=e.get("note"), t_end=e.get("t_ms"))
        elif ty == "artifact" and isinstance(e.get("payload"), dict):
            k, p = e.get("kind"), e["payload"]
            if k == "chart":
                t["chart"] = p
            elif k == "overlay_axis":
                t["axis"] = p
            elif k == "overlay_bar":
                t["bars"].append(p)
            elif k == "verification":
                t["verification"] = p
            elif k == "summary":
                t["summary"] = p
        elif ty == "done":
            t["done"] = e
            if isinstance(e.get("summary"), dict):
                t["summary"] = e["summary"]
    if t["done"]:
        for d in t["done"].get("stages") or []:
            if isinstance(d, dict) and d.get("stage") in STAGES:
                s = t["stage"].setdefault(d["stage"], {})
                s.setdefault("status", d.get("status"))
                if s.get("duration_ms") is None:
                    s["duration_ms"] = _num(d.get("duration_ms"))
    t["mode"] = t["mode"] or ((t["summary"] or {}).get("model") or {}).get("mode")
    return t


def _attach_images(tasks: list[dict]) -> None:
    budget = MAX_IMG_TOTAL
    for t in tasks:
        raw = _decode_png((t["chart"] or {}).get("image"))
        if raw and budget - len(raw) >= 0:
            try:
                with PILImage.open(io.BytesIO(raw)) as im:
                    t["png_size"] = im.size
                t["png"], budget = raw, budget - len(raw)
            except Exception:  # noqa: BLE001
                t["png"] = None


def classify(t: dict) -> str:
    s = t["summary"]
    if t["done"] is None or not s:
        return "run_failed"
    ver = s.get("verification_status")
    if ver != "ok" or s.get("verification_agrees") is False:
        return "rejected"
    if (t["stage"].get("MODEL") or {}).get("status") == "failed":
        return "api_error"
    return s.get("verdict") or "not_evaluated"


CAT_TEXT = {"correct": "Correct answer", "wrong": "AI error (incorrect answer)", "unparseable": "Parsing failure (no usable ANSWER line)",
            "truncated": "Truncated model response", "rejected": "Verification rejection", "api_error": "Provider error",
            "run_failed": "Pipeline failure", "not_evaluated": "Not evaluated (no model asked)"}


def rejection_kind(t: dict) -> str:
    v = t["verification"] or {}
    if v.get("reason") == "ambiguity" or v.get("status") == "dropped":
        return "Ambiguity gate (pixel gap below threshold)"
    if v.get("agrees") is False:
        return "Verifier disagrees with ground truth"
    return "Verifier rejection"


def _log(t, stage, fn=None):
    for exact in (True, False):
        for e in t["logs"]:
            f = str(e.get("fn", ""))
            if e.get("stage") == stage and (fn is None or (f == fn if exact else f.startswith(fn))):
                return e
    return None


def _data(t, stage, fn=None) -> dict:
    e = _log(t, stage, fn)
    return e.get("data") if e and isinstance(e.get("data"), dict) else {}


def _dur(t, stage):
    return (t["stage"].get(stage) or {}).get("duration_ms")


def _dims(t):
    s = t["summary"] or {}
    return KNOB_NAME.get(s.get("knob"), s.get("knob") or "n/a")


# ================================================================ aggregate metrics
def metrics(tasks: list[dict], requested: int) -> dict:
    cats = [classify(t) for t in tasks]
    n = lambda c: sum(1 for x in cats if x == c)  # noqa: E731
    ev = sum(n(c) for c in ("correct", "wrong", "unparseable", "truncated"))
    gen = sum(1 for t in tasks if t["chart"] or t["summary"])
    ver_ok = sum(1 for c in cats if c not in ("rejected", "run_failed"))
    lat = [t["summary"]["live"]["latency_ms"] for t in tasks if t["summary"] and t["summary"].get("live") and _num(t["summary"]["live"].get("latency_ms")) is not None]
    tin = sum((t["summary"]["live"].get("input_tokens") or 0) for t in tasks if t["summary"] and t["summary"].get("live"))
    tout = sum((t["summary"]["live"].get("output_tokens") or 0) for t in tasks if t["summary"] and t["summary"].get("live"))
    cost = sum((t["summary"]["live"].get("cost_usd") or 0) for t in tasks if t["summary"] and t["summary"].get("live"))
    has_live = any(t["summary"] and t["summary"].get("live") for t in tasks)
    return {"cats": cats, "requested": requested, "generated": gen, "verified": ver_ok, "rejected": n("rejected"),
            "run_failed": n("run_failed"), "api_error": n("api_error"), "evaluated": ev, "correct": n("correct"), "wrong": n("wrong"),
            "unparseable": n("unparseable"), "truncated": n("truncated"), "not_evaluated": n("not_evaluated"),
            "accuracy": (n("correct") / ev * 100) if ev else None, "accept_rate": (ver_ok / gen * 100) if gen else None,
            "lat": lat, "lat_mean": sum(lat) / len(lat) if lat else None, "tin": tin, "tout": tout, "cost": cost, "has_live": has_live}


# ================================================================ page furniture
def _make_canvas(report_id: str):
    class NC(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._saved)
            for st in self._saved:
                self.__dict__.update(st)
                if self._pageNumber > 1:
                    self.setFont("Inter", 6.8)
                    self.setFillColor(GREY)
                    self.drawRightString(210 * mm - MARGIN_X, 10.5 * mm, f"Page {self._pageNumber} of {total}")
                super().showPage()
            super().save()

    return NC


def _cover_page(c, doc):
    c.saveState()
    c.setFillColor(K)
    c.rect(0, 0, 210 * mm, 297 * mm, stroke=0, fill=1)
    c.setFillColor(Y)
    c.rect(0, 0, 8 * mm, 297 * mm, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#1B1B1B"))
    for i in range(9):  # faint bar-chart motif
        h = [38, 64, 28, 80, 52, 96, 44, 70, 58][i] * mm
        c.rect(110 * mm + i * 10 * mm, 20 * mm, 7 * mm, h, stroke=0, fill=1)
    c.setFillColor(Y)
    c.rect(110 * mm, 20 * mm, 90 * mm, 0.8 * mm, stroke=0, fill=1)
    c.restoreState()


def _body_page(c, doc):
    c.saveState()
    c.setFillColor(K)
    c.rect(MARGIN_X, 283 * mm, 6 * mm, 5.2 * mm, stroke=0, fill=1)
    c.setFillColor(Y)
    c.setFont("Mono-Bold", 6.4)
    c.drawCentredString(MARGIN_X + 3 * mm, 284.8 * mm, "DB")
    c.setFillColor(K)
    c.setFont("Inter-Bold", 8)
    c.drawString(MARGIN_X + 8 * mm, 284.6 * mm, "DIALBENCH")
    c.setFillColor(GREY)
    c.setFont("Inter", 7)
    c.drawString(MARGIN_X + 30 * mm, 284.6 * mm, "Visual Intelligence Benchmark Report")
    c.setFont("Mono", 6.6)
    c.drawRightString(210 * mm - MARGIN_X, 284.6 * mm, doc._rid)
    c.setStrokeColor(Y)
    c.setLineWidth(1.2)
    c.line(MARGIN_X, 281.6 * mm, 210 * mm - MARGIN_X, 281.6 * mm)
    c.setStrokeColor(LINE)
    c.setLineWidth(0.4)
    c.line(MARGIN_X, 14.5 * mm, 210 * mm - MARGIN_X, 14.5 * mm)
    c.setFillColor(GREY)
    c.setFont("Inter", 6.8)
    c.drawString(MARGIN_X, 10.5 * mm, "Team ConsoleLog  |  Innodata AI Hackathon 2026")
    c.drawCentredString(105 * mm, 10.5 * mm, SITE.replace("https://", ""))
    c.restoreState()


class Doc(BaseDocTemplate):
    def afterFlowable(self, fl):
        if isinstance(fl, SectionHead):
            key = f"sec{fl.num}_{id(fl)}"
            self.canv.bookmarkPage(key)
            self.canv.addOutlineEntry(fl.toc[0], key, 0, 0)


# ================================================================ small builders
def _mono_block(text: str, width: int = 104, max_chars: int = 12000) -> Table:
    text = clean(text)
    cut = len(text) > max_chars
    lines: list[str] = []
    for ln in text[:max_chars].splitlines() or [""]:
        lines += textwrap.wrap(ln, width, break_long_words=True, replace_whitespace=False) or [""]
    if cut:
        lines.append(f"[... {len(text) - max_chars} further characters not shown]")
    rows = [[Preformatted("\n".join(lines[i:i + 10]), ST["mono"])] for i in range(0, len(lines), 10)]
    t = Table(rows, colWidths=[CONTENT_W], splitByRow=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("LINEBEFORE", (0, 0), (0, -1), 1.6, Y),
                           ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 0)]))
    return t


def _note(text: str, tone: str = "info") -> Table:
    col = {"info": Y, "warn": WARN, "bad": BAD}[tone]
    t = Table([[P(text, "body")]], colWidths=[CONTENT_W])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), PANEL), ("LINEBEFORE", (0, 0), (0, -1), 2.4, col),
                           ("LEFTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
    return t


def _sub(num: str, title: str) -> list:
    return [CondPageBreak(40 * mm), P(f"{num}  {title}", "h2")]


def _pairs(*imgs) -> Table:
    t = Table([list(imgs)], colWidths=[CONTENT_W / 2] * len(imgs))
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (0, 0), 4),
                           ("RIGHTPADDING", (1, 0), (1, 0), 0)]))
    return t


def _fmt_time(epoch_ms) -> str:
    if not epoch_ms:
        return "n/a"
    return datetime.fromtimestamp(epoch_ms / 1000, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _secs(ms) -> str:
    if ms is None:
        return "n/a"
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.2f} s"


# ================================================================ sections
def sec_cover(ctx) -> list:
    m = ctx["m"]
    meta = [("REPORT ID", ctx["rid"]), ("RUN ID", ctx["run_id"]), ("EVALUATED", _fmt_time(ctx["epoch"])),
            ("AI MODEL", ctx["model_id"]), ("EVALUATION MODE", MODE_LABEL.get(ctx["mode"], ctx["mode"] or "n/a")),
            ("TASKS", ctx["tasks_text"]), ("EXECUTION DURATION", _secs(ctx["duration_ms"])),
            ("DEPLOYMENT COMMIT", (ctx["commit"] or "unknown")[:12]), ("WEBSITE", SITE), ("GITHUB", REPO)]
    rows = [[Paragraph(esc(k), ST["cover_l"]), Paragraph(esc(v), ST["cover_v"])] for k, v in meta]
    t = Table(rows, colWidths=[40 * mm, 110 * mm])
    t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#3A3A36")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("TOPPADDING", (0, 0), (-1, -1), 4.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 4.2), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    out = [Spacer(1, 38 * mm), Paragraph("DIALBENCH", ST["cover_k"]), Spacer(1, 3 * mm)]
    bar = Table([[""]], colWidths=[60 * mm], rowHeights=[2.2 * mm])
    bar.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), Y)]))
    bar.hAlign = "LEFT"
    out += [bar, Spacer(1, 7 * mm), Paragraph("Visual Intelligence Benchmark Report", ST["cover_t"]),
            Spacer(1, 2 * mm), Paragraph("A Controlled Visual Stress-Testing Framework for Multimodal AI", ST["cover_s"]),
            Spacer(1, 9 * mm), Paragraph("Team ConsoleLog", ST["cover_t"]), Paragraph("Innodata AI Hackathon 2026", ST["cover_s"]),
            Spacer(1, 15 * mm), t]
    if ctx["partial"]:
        out += [Spacer(1, 6 * mm), Paragraph(f'<font color="#FFD600"><b>PARTIAL REPORT</b></font> <font color="#D6D6D0">{esc(ctx["partial_reason"])}</font>', ST["cover_s"])]
    return out + [NextPageTemplate("body"), PageBreak()]


def sec_summary(ctx) -> list:
    m, single = ctx["m"], ctx["single"]
    out = [SectionHead("02", "Executive Summary")]
    t = ctx["tasks"][0]
    s = t["summary"] or {}
    if single:
        v = s.get("verdict")
        items = [("Verification", "PASS" if ctx["cats"][0] not in ("rejected", "run_failed") else "REJECTED"),
                 ("Model verdict", (v or "not scored").upper()), ("Ground truth", fm(s.get("ground_truth"))),
                 ("Pixel-recovered answer", fm(s.get("pixel_answer"))), ("Model answer (parsed)", fm(s.get("parsed"))),
                 ("Evaluation mode", MODE_SHORT.get(ctx["mode"], "n/a")), ("Total execution time", _secs(s.get("total_ms"))),
                 ("Bars measured", f"{s.get('bars_detected', 'n/a')}")]
        lv = s.get("live")
        if lv:
            items += [("Model latency", _secs(lv.get("latency_ms"))), ("Tokens in / out", f"{lv.get('input_tokens')} / {lv.get('output_tokens')}"),
                      ("Estimated cost", "n/a" if lv.get("cost_usd") is None else f"${lv['cost_usd']:.5f}")]
        out += [metric_blocks(items, 4), Spacer(1, 3 * mm)]
        out += [_note("This is a single-task run: the verdict above concerns one chart. It says nothing about the model's overall accuracy, "
                      "so no benchmark accuracy is reported. Use a Full Benchmark run for accuracy estimates.")]
    else:
        items = [("Tasks requested", str(m["requested"])), ("Tasks generated", str(m["generated"])), ("Independently verified", str(m["verified"])),
                 ("Rejected by verifier", str(m["rejected"])), ("Evaluated by model", str(m["evaluated"])), ("Correct", str(m["correct"])),
                 ("Incorrect", str(m["wrong"])), ("Unparseable / truncated", f"{m['unparseable']} / {m['truncated']}"),
                 ("Accuracy (evaluated only)", "n/a" if m["accuracy"] is None else f"{m['accuracy']:.1f}%"),
                 ("Verification acceptance", "n/a" if m["accept_rate"] is None else f"{m['accept_rate']:.1f}%"),
                 ("Provider errors / pipeline failures", f"{m['api_error']} / {m['run_failed']}"),
                 ("Total execution time", _secs(ctx["duration_ms"]))]
        if m["lat_mean"] is not None:
            items += [("Mean model latency", _secs(m["lat_mean"]))]
        if m["has_live"]:
            items += [("Tokens in / out", f"{m['tin']} / {m['tout']}"), ("Estimated cost", f"${m['cost']:.4f}")]
        out += [metric_blocks(items, 4), Spacer(1, 3 * mm)]
        acc = "no tasks were evaluated by a model" if m["accuracy"] is None else f"{m['correct']} of {m['evaluated']} evaluated tasks were answered correctly ({m['accuracy']:.1f}%)"
        out += [P(f"What the results mean. Of {m['requested']} requested tasks, {m['generated']} were generated and {m['verified']} passed independent pixel "
                  f"verification; {m['rejected']} were rejected and never shown to a model. Accuracy counts evaluated tasks only: {acc}. Rejected tasks, "
                  f"provider errors and pipeline failures are reported separately and are excluded from accuracy.")]
        if m["evaluated"] and m["evaluated"] < 30:
            out += [_note(f"Small sample: with only {m['evaluated']} evaluated tasks this accuracy is a rough indication, not a precise estimate.", "warn")]
    if ctx["partial"]:
        out += [_note("PARTIAL REPORT: " + ctx["partial_reason"], "warn")]
    return out


def sec_config(ctx) -> list:
    out = [SectionHead("03", "Experiment Configuration")]
    t = ctx["tasks"][0]
    s = t["summary"] or {}
    mode = ctx["mode"]
    pairs = [("Evaluation mode", MODE_LABEL.get(mode, mode or "n/a")), ("Model", ctx["model_id"])]
    if mode == "gemini":
        pairs.append(("Request settings", f"temperature {service.LIVE_TEMPERATURE}, max output tokens {service.LIVE_MAX_TOKENS}; image + question text only"))
    if ctx["single"]:
        d = _data(t, "DIFFICULTY", "make_task")
        pairs += [("Seed", str(s.get("seed", "n/a"))), ("Difficulty dimension", f"{_dims(t)} ({s.get('knob')})"),
                  ("Difficulty level", f"L{s.get('level')}: {s.get('level_label')}"), ("Level setting", json.dumps(d.get("setting")) if d else "n/a"),
                  ("Question type", s.get("qtype", "n/a")), ("Question", s.get("question", "n/a")),
                  ("Task identifier", s.get("task_id", "n/a")), ("Scene specification hash", s.get("spec_hash", "n/a"))]
        out.append(kv_table(pairs))
        labels, values = _scene(t)
        if labels:
            rows = [[P("Category", "cellh"), P("Value (ground-truth data)", "cellh")]] + [[P(l, "cell"), P(fm(v, 2), "cellm")] for l, v in zip(labels, values)]
            sd = _data(t, "SPEC", "make_task")
            out += [Spacer(1, 3 * mm), P(f"Actual scene specification ({sd.get('n_bars', len(labels))} bars, family: {sd.get('family', 'n/a')})", "h3"),
                    data_table(rows, [70 * mm, 50 * mm], align_right=(1,))]
        style = d.get("style") if d else None
        if style:
            out += [Spacer(1, 3 * mm), P("Rendering configuration (style dictionary passed to the renderer)", "h3"), _mono_block(json.dumps(style, indent=1, default=str), 100)]
        rd = _data(t, "RENDER", "render")
        if rd:
            out += [Spacer(1, 2 * mm), kv_table([("Renderer", "Matplotlib (Agg backend), static PNG"), ("Image", f"{rd.get('width')} x {rd.get('height')} px, {rd.get('png_bytes')} bytes"),
                                                  ("Pixel array", str(rd.get("pixel_array")))])]
    else:
        b = ctx["bench"]
        dim = b.get("dimension")
        pairs += [("Tasks requested", str(ctx["m"]["requested"])), ("Tasks completed", f"{len(ctx['tasks'])}"),
                  ("Dimensions", f"{KNOB_NAME.get(dim, dim)} only, every level" if dim and dim != "all" else "all six dimensions, every level"),
                  ("Task source", {"recorded": "tasks from the stored recorded benchmark", "fresh": "freshly generated tasks (seeds counted up from the first seed)"}.get(b.get("source"), "n/a"))]
        if b.get("source") == "fresh":
            pairs.append(("First seed", str(b.get("seed0"))))
        out.append(kv_table(pairs))
    th = [("Ambiguity gate (MARGIN_FRACTION)", "0.0075 x chart height: an argmax or comparison whose pixel gap is smaller is dropped"),
          ("Tick match tolerance (TICK_MATCH_PX)", "1.5 px between the pixel-detected tick rows and the sidecar geometry"),
          ("Numeric tolerance (read value)", "max(0.02 |v|, 0.005 x axis span)"), ("Ratio tolerance", "max(0.05 |r|, 0.05)"),
          ("Experimental controls", "ground truth fixed before any pixel exists; verification uses the pixels alone; only verified tasks are shown to models; "
                                    "the model receives the chart image and question text, never the answer or verifier measurements")]
    vd = ctx["tasks"][0]["verification"] or {}
    if vd.get("margin_fraction"):
        th[0] = (th[0][0], f"{vd['margin_fraction']} x chart height ({vd.get('chart_height_px')} px) = {fm(vd.get('gate_px'))} px for this chart")
    out += [Spacer(1, 3 * mm), P("Verification thresholds and experimental controls", "h3"), kv_table(th, 52 * mm)]
    out += [Spacer(1, 2 * mm), P("Reproduce this configuration", "h3"), _mono_block(ctx["repro_cmd"], 100)]
    return out


def _scene(t):
    d = _data(t, "SPEC", "make_task")
    labels, values = d.get("labels"), d.get("values")
    v = t["verification"] or {}
    if not isinstance(values, list) and v.get("bars"):
        labels, values = [b["label"] for b in v["bars"]], [b["true_value"] for b in v["bars"]]
    if isinstance(labels, list) and isinstance(values, list) and len(labels) == len(values):
        return labels, values
    return None, None


def _stage_io(t) -> dict:
    s, v = t["summary"] or {}, t["verification"] or {}
    ci, sd, sp = _data(t, "INPUT", "check_config"), _data(t, "SEED"), _data(t, "SPEC", "make_task")
    df, rd, ml = _data(t, "DIFFICULTY", "make_task"), _data(t, "RENDER", "render"), None
    for e in t["logs"]:
        if e.get("stage") == "MODEL" and isinstance(e.get("data"), dict) and "reply" in e["data"]:
            ml = e["data"]
    sc = _data(t, "SCORE", "score")
    return {
        "INPUT": (f"seed {s.get('seed')}, {s.get('knob')}, level {s.get('level')}, qtype {ci.get('qtype', s.get('qtype'))}", "validated configuration"),
        "SEED": (f"seed {s.get('seed')}", "derived field seeds: " + json.dumps(sd.get("derived"), default=str)),
        "SPEC": ("derived seeds", f"{sp.get('n_bars', 'n/a')} bars, family {sp.get('family', 'n/a')}; spec hash {str(s.get('spec_hash', ''))[:12]}; question {s.get('qtype')}"),
        "DIFFICULTY": (f"{s.get('knob')} level {s.get('level')}", f"{s.get('level_label')}; setting {json.dumps(df.get('setting'), default=str)}"),
        "RENDER": ("scene spec + style", f"{rd.get('width', 'n/a')}x{rd.get('height', 'n/a')} px, {rd.get('png_bytes', 'n/a')} bytes, sha256 {rd.get('sha256', 'n/a')}"),
        "VERIFY": ("rendered pixels + sidecar", f"status {v.get('status', 'n/a')}; {s.get('bars_detected', 'n/a')} bars measured; pixel answer {fm(v.get('pixel_answer'))}; gap {fm(v.get('margin_px'))} px"),
        "MODEL": ("chart image + question text", (f"{(s.get('model') or {}).get('model')} reply, {len(ml['reply'])} chars" if ml else "no model response in this run")),
        "SCORE": ("model reply + ground truth", (f"parsed {fm(s.get('parsed'))} -> {s.get('verdict')}" if s.get("verdict") else "not scored")),
        "REPORT": ("all stage outputs", f"summary for task {s.get('task_id', 'n/a')}; total {_secs(s.get('total_ms'))}"),
    }


def sec_architecture(ctx) -> list:
    out = [SectionHead("04", "Execution Architecture")]
    tasks, single = ctx["tasks"], ctx["single"]
    stages = []
    for st in STAGES:
        ds = [x for x in (_dur(t, st) for t in tasks) if x is not None]
        status = (tasks[0]["stage"].get(st) or {}).get("status") or "pending"
        stages.append((st, status, (sum(ds) / len(ds)) if ds else None))
    out += [P("Every run executes the same nine stages in the Python engine. Durations are measured wall-clock times"
              + ("." if single else f" (mean over {len(tasks)} tasks; status shown for the first task)."), "body"), PipelineDiagram(stages), Spacer(1, 3 * mm)]
    io_ = _stage_io(tasks[0])
    rows = [[P(h, "cellh") for h in ("Stage", "Actual inputs", "Actual outputs", "Duration", "Status")]]
    for st in STAGES:
        sd = tasks[0]["stage"].get(st) or {}
        stat = sd.get("status") or "pending"
        col = {"done": HEX_OK, "failed": HEX_BAD}.get(stat, HEX_GREY)
        rows.append([P(st, "cellb"), P(io_[st][0], "cell"), P(io_[st][1], "cell"), P(_secs(sd.get("duration_ms")), "cellm"),
                     R(f'<font color="{col}"><b>{esc(stat.upper())}</b></font>', "cell")])
    out += [P("Stage ledger" + (" (first task of the run)" if not single else ""), "h3"),
            data_table(rows, [20 * mm, 40 * mm, 72 * mm, 22 * mm, 20 * mm])]
    names = [st for st in STAGES]
    vals = [(sum(x for x in (_dur(t, st) for t in tasks) if x is not None) / max(1, len([1 for t in tasks if _dur(t, st) is not None]))) for st in names]
    fig = bar_chart("Stage-wise execution duration" + ("" if single else " (mean per task)"), names, vals, "milliseconds", horizontal=True,
                    annot=[f"{v:.1f} ms" for v in vals], w=170, h=62)
    out += [Spacer(1, 3 * mm), chart_flowable(fig, CONTENT_W)]
    if any(s.get("note") for s in tasks[0]["stage"].values()):
        out += [P("Stage notes: " + "; ".join(f"{k}: {v['note']}" for k, v in tasks[0]["stage"].items() if v.get("note")), "small")]
    return out


# ---------------------------------------------------------------- 05 visual task and pixel verification
def _task_visual(ctx, t, heading) -> list:
    s, v = t["summary"] or {}, t["verification"] or {}
    out = [CondPageBreak(95 * mm), P(heading, "h2")]
    ch = t["chart"] or {}
    if t["png"]:
        w = (CONTENT_W - 4 * mm) / 2
        px_w, px_h = t["png_size"]
        out += [_pairs(ChartImage(t["png"], w, px_w, px_h), OverlayImage(t["png"], w, px_w, px_h, t["axis"], (v.get("bars") or t["bars"]))),
                P("Left: chart exactly as rendered by the engine. Right: the same pixels with the verifier's measurements drawn from its recorded coordinates.", "small"),
                LegendRow()]
    else:
        out += [_note("The chart image was not retained for this task (report size budget). The verifier measurements below come from the trace.", "warn")]
    h = hashlib.sha256(t["png"]).hexdigest() if t["png"] else None
    hash_txt = (h or "n/a") + ("  (matches the hash reported by the engine)" if h and h == s.get("png_sha256") else
                                "  (DIFFERS from engine hash)" if h else "")
    size = f"{t['png_size'][0]} x {t['png_size'][1]} px" if t["png_size"] else (f"{ch.get('width')} x {ch.get('height')} px" if ch else "n/a")
    out += [Spacer(1, 2 * mm), kv_table([
        ("Question", s.get("question") or ch.get("question") or "n/a"), ("Task identifier", s.get("task_id") or ch.get("task_id") or "n/a"),
        ("Image dimensions", size), ("Image hash (sha256)", hash_txt),
        ("Difficulty configuration", f"{_dims(t)} L{s.get('level')} ({s.get('level_label')}), seed {s.get('seed')}"),
        ("Mathematical ground truth", fm(s.get("ground_truth"))), ("Independently recovered answer", fm(s.get("pixel_answer"))),
        ("Verification verdict", R(badge("PASS", HEX_OK, "#FFFFFF") if classify_ver(t) else badge("REJECTED", HEX_BAD, "#FFFFFF"), "cell"))], 44 * mm)]
    bars = v.get("bars") or []
    if bars:
        k = abs((v.get("calibration") or {}).get("scale") or 0)
        rows = [[P(h_, "cellh") for h_ in ("Category", "Source value", "Pixel height", "Recovered value", "Error", "Status")]]
        extra = []
        for i, b in enumerate(bars, start=1):
            rec, tv = _num(b.get("recovered")), _num(b.get("true_value"))
            err = None if rec is None or tv is None else rec - tv
            ok = err is not None and abs(err) <= k + 1e-9
            rows.append([P(b.get("label"), "cell"), P(fm(tv, 2), "cellm"), P("n/a" if b.get("height_px") is None else f"{b['height_px']} px", "cellm"),
                         P(fm(rec, 2), "cellm"), P("n/a" if err is None else f"{err:+.2f}", "cellm"),
                         R(f'<font color="{HEX_OK if ok else HEX_BAD}"><b>{"OK" if ok else "OUT"}</b></font>', "cell")])
        out += [Spacer(1, 3 * mm), P("Recovered results (all values measured by the verifier)", "h3"),
                data_table(rows, [48 * mm, 28 * mm, 28 * mm, 32 * mm, 22 * mm, 20 * mm], align_right=(1, 2, 3, 4)),
                P(f"Status OK: the recovered value is within one pixel of resolution ({fm(k, 3)} data units per pixel) of the source value. "
                  "This measures the task's verifiability, not the AI model's accuracy.", "small")]
    return out


def classify_ver(t) -> bool:
    s = t["summary"] or {}
    return s.get("verification_status") == "ok" and s.get("verification_agrees") is not False


def sec_visual(ctx) -> list:
    out = [PageBreak(), SectionHead("05", "Visual Task and Pixel Verification")]
    if ctx["single"]:
        return out + _task_visual(ctx, ctx["tasks"][0], "Task 1")
    feats = ctx["featured"]
    out.append(P(f"Detailed pixel evidence is shown for {len(feats)} featured tasks (the first verified tasks, then failures); the full task ledger is in Section 10.", "body"))
    for n, t in enumerate(feats, start=1):
        s = t["summary"] or {}
        out += _task_visual(ctx, t, f"Task {t['i'] + 1}: {_dims(t)} L{s.get('level')}, seed {s.get('seed')}")
    return out


# ---------------------------------------------------------------- 06 mathematical computation
def _lab(s) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(s)) or "x"


def _mathblock(title, general, defs, subs, result, threshold, verdict_ok, verdict_text) -> list:
    out = [CondPageBreak(60 * mm), P(title, "h3"), P("1. General equation", "lab")]
    out += [tex_flowable(g) for g in general]
    out += [P("2. Variable definitions", "lab"), P("; ".join(defs), "small"), P("3. Actual numerical substitution and intermediate calculation", "lab")]
    out += [tex_flowable(s_) for s_ in subs]
    out += [P("4. Final calculated result", "lab"), tex_flowable(result)]
    col = HEX_OK if verdict_ok else HEX_BAD
    out += [P("5. Threshold and interpretation", "lab"),
            R(f"{esc(threshold)} &nbsp; <font color=\"{col}\"><b>{'PASS' if verdict_ok else 'FAIL'}</b></font>: {esc(verdict_text)}", "body"), Spacer(1, 2 * mm)]
    return out


def sec_math(ctx) -> list:
    t = ctx["math_task"]
    out = [PageBreak(), SectionHead("06", "Mathematical Computation")]
    v = (t or {}).get("verification")
    if not v:
        return out + [P("No verification measurements are available, so no calculation can be shown.", "body")]
    s = t["summary"] or {}
    cal, bars = v["calibration"], v.get("bars") or []
    f = lambda x, d=2: fm(x, d)  # noqa: E731
    out.append(P("All constants (0.0075, 1.5 px, 0.02, 0.005, 0.05) and formulas are those of the Python engine (dialbench.verify, dialbench.normalize). "
                 f"The values below are the measurements of {_dims(t)} L{s.get('level')}, seed {s.get('seed')}.", "body"))
    k = cal["scale"]
    ticks = (t["axis"] or {}).get("ticks") or []
    tick_ok = all(x.get("match") for x in ticks) if ticks else None
    out += _mathblock("6.1  Axis calibration", [r"k=\dfrac{v_1-v_0}{y_0-y_1}"],
                      ["v0, y0: value and pixel row of the lowest tick", "v1, y1: value and pixel row of the highest tick", "k: data units per pixel"],
                      [rf"k=\dfrac{{{f(cal['v1'])}-{f(cal['v0'])}}}{{{f(cal['y0'])}-{f(cal['y1'])}}}=\dfrac{{{f(cal['v1'] - cal['v0'])}}}{{{f(cal['y0'] - cal['y1'])}}}"],
                      rf"k={f(k, 6)}\ \mathrm{{units/px}}", f"Detected tick rows must match the sidecar within 1.5 px ({sum(1 for x in ticks if x.get('match'))}/{len(ticks)} ticks match).",
                      bool(tick_ok) if ticks else True, "pixel-only axis detection agrees with the geometry" if tick_ok else "tick cross-check could not be confirmed")
    pick = None
    q = v.get("question") or {}
    if v.get("qtype") == "read_value":
        pick = next((b for b in bars if b["label"] == q.get("label")), None)
    elif v.get("qtype") == "argmax":
        pick = max((b for b in bars if b.get("height_px")), key=lambda b: b["height_px"], default=None)
    else:
        pick = next((b for b in bars if b["label"] == q.get("a")), None)
    pick = pick or (bars[0] if bars else None)
    if pick and pick.get("top") is not None:
        lb = _lab(pick["label"])
        err = abs(pick["recovered"] - pick["true_value"])
        out += _mathblock(f"6.2  Bar height and pixel-to-value recovery ({pick['label']})",
                          [r"h_i=(\mathrm{bottom}_i+1)-\mathrm{top}_i", r"\hat{v}_i=v_0+(y_0-\mathrm{top}_i)\,k"],
                          ["h: bar height in pixels", "top, bottom: first and last pixel rows of the bar", "v-hat: value recovered from pixels"],
                          [rf"h_{{\mathrm{{{lb}}}}}=({pick['bottom']}+1)-{pick['top']}={pick['height_px']}\ \mathrm{{px}}",
                           rf"y_0-\mathrm{{top}}={f(cal['y0'])}-{pick['top']}={f(cal['y0'] - pick['top'])}\ \mathrm{{px}}",
                           rf"\hat{{v}}_{{\mathrm{{{lb}}}}}={f(cal['v0'])}+({f(cal['y0'])}-{pick['top']})\times{f(k, 6)}"],
                          rf"\hat{{v}}_{{\mathrm{{{lb}}}}}={f(pick['recovered'])}\quad(\mathrm{{source}}\ v={f(pick['true_value'])})",
                          f"|v-hat - v| = {f(err, 3)} must not exceed one pixel of resolution |k| = {f(abs(k), 3)}.",
                          err <= abs(k) + 1e-9, "the pixels reproduce the source value to within one pixel")
    qt = v.get("qtype")
    if qt in ("argmax", "compare_two"):
        gap, tau = v.get("margin_px"), v.get("gate_px")
        hs = [b.get("height_px") for b in bars]
        ok_gap = gap is not None and tau is not None and gap >= tau
        out += _mathblock("6.3  Ambiguity threshold", [r"\left|h_a-h_b\right|\ \geq\ \tau,\qquad \tau=0.0075\,H"],
                          ["h_a, h_b: heights of the two compared bars (the two tallest for argmax)", "H: chart height in pixels", "tau: minimum separable gap"],
                          [rf"\tau=0.0075\times{v.get('chart_height_px')}={f(tau)}\ \mathrm{{px}}", rf"\mathrm{{gap}}={f(gap)}\ \mathrm{{px}}"],
                          rf"\mathrm{{gap}}={f(gap)}\ \geq\ \tau={f(tau)}" if ok_gap else rf"\mathrm{{gap}}={f(gap)}\ <\ \tau={f(tau)}",
                          "The gap must be at least tau, otherwise the comparison is dropped as ambiguous.", ok_gap,
                          "comparison is unambiguous" if ok_gap else "comparison dropped as ambiguous")
        agree = bool(v.get("agrees"))
        heights = ",".join(str(x) for x in hs)
        out += _mathblock("6.4  Argmax and answer comparison",
                          [r"\mathrm{answer}=\arg\max_i\,h_i" if qt == "argmax" else r"\mathrm{answer}=\arg\max_{i\in\{a,b\}}h_i"],
                          ["answer: label of the tallest (or taller of the two) bar"],
                          [rf"h=({heights})\ \mathrm{{px}}"], rf"\mathrm{{pixel\ answer}}=\mathrm{{{_lab(v.get('pixel_answer'))}}},\quad \mathrm{{ground\ truth}}=\mathrm{{{_lab(v.get('truth'))}}}",
                          "The independently recovered answer must equal the ground truth.", agree, "pixel answer agrees with the ground truth" if agree else "pixel answer disagrees")
    elif qt == "read_value":
        tol = v.get("tolerance")
        err = abs(float(v["pixel_answer"]) - float(v["truth"]))
        out += _mathblock("6.3  Numerical tolerance", [r"\mathrm{tol}=\max\left(0.02\,|v|,\ 0.005\,(v_{max}-v_{min})\right)"],
                          ["v: ground-truth value", "v_max - v_min: axis span in data units"],
                          [rf"\mathrm{{tol}}=\max(0.02\times{f(v['truth'])},\ 0.005\times{f(v.get('axis_span'))})=\max({f(0.02 * abs(float(v['truth'])), 4)},\ {f(0.005 * float(v.get('axis_span') or 0), 4)})"],
                          rf"\mathrm{{tol}}={f(tol, 4)}", "The recovered value must lie within tol of the ground truth.", err <= (tol or 0) + 1e-9,
                          f"|{f(v['pixel_answer'])} - {f(v['truth'])}| = {f(err, 4)} versus tol {f(tol, 4)}")
    elif qt == "ratio":
        tol = v.get("tolerance")
        err = abs(float(v["pixel_answer"]) - float(v["truth"]))
        out += _mathblock("6.3  Ratio calculation and tolerance", [r"\hat{r}=\dfrac{\hat{v}_a}{\hat{v}_b},\qquad \mathrm{tol}=\max(0.05\,|r|,\ 0.05)"],
                          ["v-hat a, v-hat b: recovered values of the two bars", "r: ground-truth ratio"],
                          [rf"\hat{{r}}={f(v['pixel_answer'], 4)},\quad r={f(v['truth'], 4)}", rf"\mathrm{{tol}}=\max(0.05\times{f(v['truth'], 4)},\ 0.05)={f(tol, 4)}"],
                          rf"|\hat{{r}}-r|={f(err, 4)}", "The recovered ratio must lie within tol of the ground truth ratio.", err <= (tol or 0) + 1e-9,
                          "recovered ratio agrees with the ground truth")
    # scoring of the model's answer
    if s.get("reply") and s.get("verdict"):
        ans = s.get("parsed")
        correct = s.get("verdict") == "correct"
        if ans is None:
            out += _mathblock("6.5  Answer scoring (model answer)", [r"\mathrm{correct}\ \Leftrightarrow\ \mathrm{parsed\ answer\ matches\ the\ ground\ truth}"],
                              ["the final ANSWER line is parsed first; a reply without a usable ANSWER line is 'unparseable'"],
                              [r"\mathrm{parsed\ answer}=arnothing"], rf"\mathrm{{verdict}}=\mathrm{{{_lab(s['verdict'])}}}",
                              "An unparseable reply cannot be scored as correct.", False, f"verdict: {s['verdict']}")
        elif qt in ("read_value", "ratio") and isinstance(ans, (int, float)) and v.get("tolerance") is not None:
            diff = abs(float(ans) - float(v["truth"]))
            out += _mathblock("6.5  Answer scoring (model answer)", [r"\mathrm{correct}\ \Leftrightarrow\ \left|a-v\right|\ \leq\ \mathrm{tol}"],
                              ["a: parsed model answer", "v: ground truth", "tol: tolerance from 6.3"],
                              [rf"\left|{f(ans, 4)}-{f(v['truth'], 4)}\right|={f(diff, 4)}"], rf"{f(diff, 4)}\ {'\\leq' if correct else '>'}\ {f(v['tolerance'], 4)}",
                              "The model answer is correct when it lies within the tolerance.", correct, f"verdict: {s['verdict']}")
        else:
            out += _mathblock("6.5  Answer scoring (model answer)", [r"\mathrm{correct}\ \Leftrightarrow\ \mathrm{label}(a)=\mathrm{ground\ truth}"],
                              ["a: label parsed from the model's ANSWER line"],
                              [rf"\mathrm{{label}}(a)=\mathrm{{{_lab(ans)}}},\quad \mathrm{{ground\ truth}}=\mathrm{{{_lab(s.get('ground_truth'))}}}"],
                              rf"\mathrm{{verdict}}=\mathrm{{{_lab(s['verdict'])}}}", "Labels are compared after normalisation.", correct, f"verdict: {s['verdict']}")
    m = ctx["m"]
    if not ctx["single"] and m["evaluated"]:
        out += _mathblock("6.6  Benchmark accuracy", [r"\mathrm{acc}=\dfrac{\#\mathrm{correct}}{\#\mathrm{evaluated}}"],
                          ["evaluated: tasks that passed verification and received a model verdict; rejected tasks, provider errors and failures are excluded"],
                          [rf"\mathrm{{acc}}=\dfrac{{{m['correct']}}}{{{m['evaluated']}}}"], rf"\mathrm{{acc}}={m['accuracy']:.2f}\%",
                          "Descriptive statistic of this run only.", True, f"{m['correct']} correct of {m['evaluated']} evaluated")
    return out


# ---------------------------------------------------------------- 07 live AI model evaluation
def _model_block(t, heading) -> list:
    s = t["summary"] or {}
    mode = t["mode"]
    out = [CondPageBreak(70 * mm), P(heading, "h2")]
    mdl = (s.get("model") or {}).get("model") or "none"
    lv = s.get("live") or {}
    badge_col = {"gemini": (HEX_K, "#FFD600"), "replay": ("#6B6B64", "#FFFFFF"), "human": ("#3C4A66", "#FFFFFF"), "none": ("#8A8A82", "#FFFFFF")}.get(mode, ("#8A8A82", "#FFFFFF"))
    out.append(R(badge(MODE_SHORT.get(mode, "n/a"), *badge_col) + "&nbsp; " + esc({
        "gemini": "Real Gemini API call made while this run executed.", "replay": "Recorded historical response from the stored benchmark; NOT a fresh inference.",
        "human": "A human typed the answer.", "none": "No model was asked in this run."}.get(mode, "")), "body"))
    sent = _data(t, "MODEL", "live_call")
    if not s.get("reply"):
        reason = (t["stage"].get("MODEL") or {}).get("note")
        errs = [e for e in t["logs"] if e.get("stage") == "MODEL" and e.get("level") in ("ERROR", "WARN")]
        txt = " ".join(str(e.get("msg")) for e in errs) or reason or "No model response was produced for this task."
        return out + [_note(txt, "warn" if mode != "gemini" else "bad")]
    rows = [("Model identifier", mdl), ("Question submitted", s.get("question") or "n/a")]
    if sent.get("sent_to_model"):
        rows += [("Sent to the model", "; ".join(sent["sent_to_model"])), ("Withheld from the model", "; ".join(sent.get("withheld", [])))]
    rows += [("Extracted ANSWER line", _answer_line(s["reply"])), ("Parsed answer", fm(s.get("parsed"))), ("Ground truth", fm(s.get("ground_truth"))),
             ("Pixel-recovered answer", fm(s.get("pixel_answer"))), ("Correctness verdict", R(verdict_badge(s.get("verdict")), "cell"))]
    if lv:
        rows += [("Inference duration", _secs(lv.get("latency_ms"))), ("Token usage", f"{lv.get('input_tokens')} in / {lv.get('output_tokens')} out"),
                 ("Estimated cost", "n/a" if lv.get("cost_usd") is None else f"${lv['cost_usd']:.5f}"), ("Finish reason", str(lv.get("finish_reason")))]
    elif mode == "replay":
        rows.append(("Latency / cost", "not measured: this response was recorded in an earlier benchmark run"))
    out += [kv_table(rows, 44 * mm), Spacer(1, 2 * mm), P("Complete raw model response", "h3"), _mono_block(s["reply"])]
    return out


def _answer_line(reply: str) -> str:
    lines = [ln for ln in str(reply).splitlines() if re.match(r"\s*\**\s*answer\s*\**\s*[:\-]", ln, re.I)]
    return lines[-1].strip() if lines else "no ANSWER line found"


def sec_model(ctx) -> list:
    out = [CondPageBreak(90 * mm), SectionHead("07", "Live AI Model Evaluation" if ctx["mode"] == "gemini" else "AI Model Evaluation")]
    if ctx["mode"] != "gemini":
        out.append(_note({"replay": "This run used RECORDED historical Gemini responses. They are real model outputs from an earlier benchmark, but no inference happened during this run.",
                          "human": "This run was answered by a human, not an AI model.", "none": "This was a verify-only run: no model was asked."}.get(ctx["mode"], "No live inference occurred in this run.")))
    if ctx["single"]:
        return out + _model_block(ctx["tasks"][0], "Task 1")
    ev = [t for t in ctx["tasks"] if (t["summary"] or {}).get("reply") and t["logs"]][:MAX_FEATURED]
    if not ev:
        return out + [P("No model responses were retained in this run.", "body")]
    out.append(P(f"Complete responses are shown for {len(ev)} tasks; model verdicts for every task are in the Section 10 ledger.", "body"))
    for t in ev:
        out += _model_block(t, f"Task {t['i'] + 1}: {_dims(t)} L{(t['summary'] or {}).get('level')}, seed {(t['summary'] or {}).get('seed')}")
    return out


# ---------------------------------------------------------------- 08 benchmark analytics
def sec_analytics(ctx) -> list:
    out = [CondPageBreak(100 * mm), SectionHead("08", "Benchmark Analytics")]
    tasks, m = ctx["tasks"], ctx["m"]
    if ctx["single"]:
        return out + [P("Aggregate analytics need several tasks; this was a single-task run. Its stage durations are in Section 04.", "body")]
    cats = m["cats"]
    figs, skipped = [], []
    ev = [(t, c) for t, c in zip(tasks, cats) if c in ("correct", "wrong", "unparseable", "truncated")]
    if ev:
        lv: dict = {}
        for t, c in ev:
            lv.setdefault((t["summary"] or {}).get("level", 0), []).append(c == "correct")
        ks = sorted(lv)
        figs.append(bar_chart("Accuracy by difficulty level (all dimensions)", [f"L{k}" for k in ks], [100 * sum(lv[k]) / len(lv[k]) for k in ks], "accuracy %",
                              (0, 112), [f"{100 * sum(lv[k]) / len(lv[k]):.0f}%\nn={len(lv[k])}" for k in ks]))
        dm: dict = {}
        for t, c in ev:
            dm.setdefault(_dims(t), []).append(c == "correct")
        names = sorted(dm)
        figs.append(bar_chart("Accuracy by difficulty dimension", names, [100 * sum(dm[k]) / len(dm[k]) for k in names], "accuracy %", horizontal=True,
                              annot=[f"{100 * sum(dm[k]) / len(dm[k]):.0f}% (n={len(dm[k])})" for k in names]))
        oc = [("Correct", m["correct"], "#1B8A3A"), ("Incorrect", m["wrong"], "#C62828"), ("Unparseable", m["unparseable"], "#B26A00"), ("Truncated", m["truncated"], "#8A8A82")]
        figs.append(bar_chart("Correct versus incorrect answers", [o[0] for o in oc], [o[1] for o in oc], "tasks", colors_=[o[2] for o in oc], annot=[str(o[1]) for o in oc]))
        run, xs, ys = 0, [], []
        for i, (t, c) in enumerate(ev, start=1):
            run += c == "correct"
            xs.append(i), ys.append(100 * run / i)
        figs.append(line_chart("Running benchmark accuracy", xs, ys, "evaluated tasks", "accuracy %"))
    else:
        skipped.append("accuracy charts (no task was evaluated by a model)")
    dims = sorted({_dims(t) for t in tasks})
    acc_s = [sum(1 for t, c in zip(tasks, cats) if _dims(t) == d and c not in ("rejected", "run_failed")) for d in dims]
    rej_s = [sum(1 for t, c in zip(tasks, cats) if _dims(t) == d and c == "rejected") for d in dims]
    fail_s = [sum(1 for t, c in zip(tasks, cats) if _dims(t) == d and c == "run_failed") for d in dims]
    figs.append(stacked_chart("Verification: accepted versus rejected", dims, [("accepted", acc_s, "#FFD600"), ("rejected", rej_s, "#C62828"), ("failed", fail_s, "#8A8A82")], "tasks"))
    if m["lat"]:
        figs.append(hist_chart("Model inference latency", [x / 1000 for x in m["lat"]], "seconds", min(12, max(4, len(m["lat"]) // 2))))
    else:
        skipped.append("latency distribution (no live inference latency was measured in this mode)")
    errs = []
    for t in tasks:
        v = t["verification"] or {}
        k = abs((v.get("calibration") or {}).get("scale") or 0)
        for b in v.get("bars") or []:
            if k and _num(b.get("recovered")) is not None and _num(b.get("true_value")) is not None:
                errs.append((b["recovered"] - b["true_value"]) / k)
    if errs:
        figs.append(hist_chart("Pixel recovery error (in pixels of resolution)", errs, "error / (units per pixel)", 15))
    names = STAGES
    vals = [sum(x for x in (_dur(t, st) for t in tasks) if x is not None) / max(1, len([1 for t in tasks if _dur(t, st) is not None])) for st in names]
    figs.append(bar_chart("Stage-wise duration (mean per task)", names, vals, "milliseconds", horizontal=True, annot=[f"{v:.1f} ms" for v in vals]))
    fc = {}
    for c in cats:
        if c not in ("correct", "not_evaluated"):
            fc[CAT_TEXT[c].split(" (")[0]] = fc.get(CAT_TEXT[c].split(" (")[0], 0) + 1
    if fc:
        figs.append(bar_chart("Failure categories", list(fc), list(fc.values()), "tasks", horizontal=True, annot=[str(v) for v in fc.values()], colors_=["#C62828"] * len(fc)))
    else:
        skipped.append("failure categories (no failures in this run)")
    w = (CONTENT_W - 4 * mm) / 2
    for i in range(0, len(figs), 2):
        pair = figs[i:i + 2]
        out.append(_pairs(*[chart_flowable(f, w) for f in pair]))
        out.append(Spacer(1, 3 * mm))
    if skipped:
        out.append(P("Not shown: " + "; ".join(skipped) + ".", "small"))
    out += [P("Statistical testing", "h2")]
    cells = ctx.get("stored_cells")
    if cells:
        rows = [[P(h, "cellh") for h in ("Dimension", "Level", "n", "Accuracy", "b", "c", "p", "p (Holm)", "Status")]]
        for c in cells[:30]:
            rows.append([P(KNOB_NAME.get(c.get("knob"), c.get("knob")), "cell"), P(f"L{c.get('level')}", "cellm"), P(str(c.get("n")), "cellm"),
                         P(fm((c.get("accuracy") or 0) * 100 if c.get("accuracy") is not None and c["accuracy"] <= 1 else c.get("accuracy"), 1, "%"), "cellm"),
                         P(fm(c.get("b")), "cellm"), P(fm(c.get("c")), "cellm"), P(fm(c.get("p"), 4), "cellm"), P(fm(c.get("p_holm"), 4), "cellm"), P(c.get("status"), "cell")])
        out += [P("McNemar and Holm results come from the stored 750-task recorded benchmark (exact McNemar per level against level 0 on the same chart, Holm-corrected; "
                  "cells with fewer than 6 discordant pairs are 'not testable at this n'). They are not computed from this run's sample.", "body"),
                data_table(rows, [30 * mm, 14 * mm, 12 * mm, 20 * mm, 10 * mm, 10 * mm, 22 * mm, 22 * mm, 38 * mm], align_right=(2, 3, 4, 5, 6, 7))]
    else:
        out += [P("No McNemar or Holm test is reported. McNemar's test needs paired outcomes for the same charts at two difficulty levels; this run did not "
                  "evaluate such pairs, so any significance claim would be unsupported. Per-level accuracies above are descriptive.", "body")]
    return out


# ---------------------------------------------------------------- 09 failure analysis
def sec_failures(ctx) -> list:
    out = [CondPageBreak(90 * mm), SectionHead("09", "Failure Case Analysis")]
    bad = [(t, c) for t, c in zip(ctx["tasks"], ctx["m"]["cats"]) if c not in ("correct", "not_evaluated")]
    if not bad:
        return out + [P("No task failed, was rejected or was answered incorrectly in this run.", "body")]
    rows = [[P(h, "cellh") for h in ("#", "Dimension / level", "Seed", "Category", "Detail")]]
    for t, c in bad[:200]:
        s, v = t["summary"] or {}, t["verification"] or {}
        det = rejection_kind(t) + (f" ({v.get('reason')})" if v.get("reason") else "") if c == "rejected" else (
            f"parsed {fm(s.get('parsed'))} vs truth {fm(s.get('ground_truth'))}" if c in ("wrong", "unparseable", "truncated") else
            ((t["stage"].get("MODEL") or {}).get("note") or "see Section 10") if c == "api_error" else "no result")
        rows.append([P(str(t["i"] + 1), "cellm"), P(f"{_dims(t)} L{s.get('level', '?')}", "cell"), P(str(s.get("seed", "n/a")), "cellm"), P(CAT_TEXT[c], "cell"), P(det, "cell")])
    out += [P(f"{len(bad)} task(s) did not end in a correct, scored answer. The categories are distinct: AI errors, verification rejections (including the ambiguity gate), "
              "parsing failures, provider errors and pipeline failures are never mixed.", "body"),
            data_table(rows, [8 * mm, 40 * mm, 18 * mm, 48 * mm, 64 * mm])]
    for t, c in bad[:MAX_FAIL_DETAIL]:
        s, v = t["summary"] or {}, t["verification"] or {}
        out += [CondPageBreak(95 * mm), P(f"Task {t['i'] + 1}: {CAT_TEXT[c]}", "h2")]
        if t["png"]:
            w = (CONTENT_W - 4 * mm) / 2
            px_w, px_h = t["png_size"]
            out.append(_pairs(ChartImage(t["png"], w, px_w, px_h), OverlayImage(t["png"], w, px_w, px_h, t["axis"], v.get("bars") or t["bars"]) if v else P("Verification overlay not available.", "small")))
        else:
            out.append(P("Chart image not retained for this task.", "small"))
        mathe = "n/a"
        if v:
            if v.get("qtype") in ("argmax", "compare_two"):
                mathe = f"gap {fm(v.get('margin_px'))} px versus threshold tau {fm(v.get('gate_px'))} px"
            else:
                mathe = f"|pixel answer - truth| versus tol {fm(v.get('tolerance'), 4)} (pixel answer {fm(v.get('pixel_answer'))}, truth {fm(v.get('truth'))})"
        pairs = [("Question", s.get("question") or (t["chart"] or {}).get("question") or "n/a"), ("Expected answer", fm(s.get("ground_truth"))),
                 ("Model response (final lines)", (s.get("reply") or "none")[-500:]), ("Parsed answer", fm(s.get("parsed"))), ("Recovered answer", fm(s.get("pixel_answer"))),
                 ("Failure reason", rejection_kind(t) + f" ({v.get('reason')})" if c == "rejected" else CAT_TEXT[c]), ("Mathematical evidence", mathe)]
        out.append(kv_table(pairs, 44 * mm))
        rel = [e for e in t["logs"] if e.get("level") in ("WARN", "ERROR")][:8]
        if rel:
            out += [P("Relevant execution log lines", "h3"), _mono_block("\n".join(f"[{e.get('ts')}] [{e.get('level')}] [{e.get('stage')}] {e.get('msg')}" for e in rel), 104)]
    return out


# ---------------------------------------------------------------- 10 execution trace
def _compact(d, n=900) -> str:
    if d in (None, {}):
        return ""
    s = json.dumps(d, separators=(",", ":"), default=str)
    return s if len(s) <= n else s[:n] + f"...[+{len(s) - n} chars]"


def _trace_table(t) -> Table:
    rows = [[P(h, "cellh") for h in ("Seq", "Time", "Stage", "Module.function", "Message and data", "ms", "Level")]]
    for e in t["logs"]:
        lv = e.get("level") or "INFO"
        col = {"ERROR": HEX_BAD, "WARN": "#B26A00"}.get(lv, "#1A1A1A")
        body = esc(e.get("msg")) + (f'<br/><font color="#5A5A55">{esc(_compact(e.get("data")))}</font>' if e.get("data") else "")
        rows.append([P(str(e.get("seq", "")), "log"), P(str(e.get("ts", "")), "log"), P(e.get("stage"), "log"), P(f"{e.get('module', '')}.{e.get('fn', '')}", "log"),
                     R(body, "log"), P("" if e.get("duration_ms") is None else fm(e["duration_ms"], 2), "log"), R(f'<font color="{col}"><b>{esc(lv)}</b></font>', "log")])
    t_ = data_table(rows, [7 * mm, 17 * mm, 16 * mm, 30 * mm, 83 * mm, 11 * mm, 14 * mm], zebra=True)
    return t_


def sec_trace(ctx) -> list:
    out = [PageBreak(), SectionHead("10", "Detailed Execution Trace")]
    out.append(P("Technical appendix. Each entry is an event emitted by the running engine: sequence number, wall-clock time, pipeline stage, module and function, message with "
                 "the recorded inputs and outputs (data values are cut at 900 characters), measured duration and level. API keys and access codes never appear.", "body"))
    if not ctx["single"]:
        rows = [[P(h, "cellh") for h in ("#", "Dimension", "Lvl", "Seed", "Category", "Render", "Verify", "Model", "Total")]]
        for t, c in zip(ctx["tasks"], ctx["m"]["cats"]):
            s = t["summary"] or {}
            rows.append([P(str(t["i"] + 1), "cellm"), P(_dims(t), "cell"), P(str(s.get("level", "?")), "cellm"), P(str(s.get("seed", "?")), "cellm"),
                         P(CAT_TEXT[c].split(" (")[0], "cell"), P(_secs(_dur(t, "RENDER")), "cellm"), P(_secs(_dur(t, "VERIFY")), "cellm"),
                         P(_secs(_dur(t, "MODEL")), "cellm"), P(_secs(s.get("total_ms")), "cellm")])
        out += [P("Task ledger (every task of the run)", "h2"), data_table(rows, [8 * mm, 34 * mm, 9 * mm, 20 * mm, 40 * mm, 16 * mm, 16 * mm, 16 * mm, 19 * mm], align_right=(5, 6, 7, 8))]
    traced = ctx["tasks"] if ctx["single"] else [t for t in ctx["tasks"] if t["logs"] and (t in ctx["featured"] or t in ctx["fail_detail"])][:MAX_TRACE]
    if not ctx["single"]:
        out.append(P(f"Complete logs are included for {len(traced)} representative tasks (featured and failed) to keep the document readable; the ledger above covers all {len(ctx['tasks'])} tasks.", "small"))
    for t in traced:
        s = t["summary"] or {}
        out += [CondPageBreak(40 * mm), P(f"Trace: task {t['i'] + 1} ({_dims(t)} L{s.get('level')}, seed {s.get('seed')}), run {t['run_id']}", "h2"), _trace_table(t)]
    return out


# ---------------------------------------------------------------- 11 reproducibility and 12 conclusion
def _ver(pkg):
    try:
        return metadata.version(pkg)
    except Exception:  # noqa: BLE001
        return "n/a"


def sec_repro(ctx) -> list:
    t = ctx["tasks"][0]
    s = t["summary"] or {}
    out = [SectionHead("11", "Reproducibility")]
    hs = sorted({(x["summary"] or {}).get("png_sha256", "")[:16] for x in ctx["tasks"] if x["summary"]})
    imgs = ", ".join(hs[:3]) + (f" (+{len(hs) - 3} more, see ledger)" if len(hs) > 3 else "")
    rows = [("Seed" if ctx["single"] else "Seed (first task)", str(s.get("seed", "see ledger"))), ("Task hash (spec)", str(s.get("spec_hash", "n/a"))), ("Task identifier", str(s.get("task_id", "n/a"))),
            ("Image hash (sha256, first 16)", imgs or "n/a"), ("Engine version", service.ENGINE_VERSION), ("Deployment commit", ctx["commit"] or "unknown"),
            ("Dependencies", f"matplotlib {_ver('matplotlib')}, numpy {_ver('numpy')}, pillow {_ver('pillow')}, reportlab {_ver('reportlab')}, fastapi {_ver('fastapi')}"),
            ("GitHub repository", REPO), ("GHCR Docker image", f"{GHCR}:latest"),
            ("Image digest", f"{GHCR_DIGEST[0]} (digest of :latest observed on {GHCR_DIGEST[1]}; resolve the current digest with `docker buildx imagetools inspect {GHCR}:latest`)")]
    out += [kv_table(rows, 44 * mm, mono_vals=True), Spacer(1, 3 * mm), P("Reproduction instructions", "h3"), _mono_block(ctx["repro_cmd"] + "\n\n# offline judge run (tests, reproducibility check, offline report; no network, mock model)\n"
                                                                                  f"docker run --rm --network none {GHCR}:latest")]
    out += [Spacer(1, 3 * mm), P("Deterministic task generation. Each specification field draws from its own seed, sha256(seed:field), so the same (dimension, level, seed) always yields the same scene "
              "specification, question, ground truth and spec hash on any machine. Chart pixels come from Matplotlib and can differ in the last bits across operating systems and font builds, "
              "so image hashes may differ between platforms while the task identity, specification, recovered values and verification decisions match (checked against the original CLI "
              "with scripts/compare_cli_web.py).", "body"),
            P("Limits of reproducing AI responses. A live model call is not reproducible: providers update models, sampling can vary even at temperature 0, and the service can change or "
              "refuse requests. Recorded responses reproduce the stored text exactly but are not fresh inference. The verification and scoring of any given reply are fully deterministic.", "body")]
    return out


def sec_conclusion(ctx) -> list:
    m, tasks, single = ctx["m"], ctx["tasks"], ctx["single"]
    out = [SectionHead("12", "Conclusion and Limitations")]
    pts = []
    if single:
        t, c = tasks[0], ctx["cats"][0]
        s = t["summary"] or {}
        pts.append("Independent verification " + ("succeeded: the answer recovered from the pixels matches the mathematical ground truth." if c not in ("rejected", "run_failed")
                                                   else f"did not accept this task ({rejection_kind(t)}), so no model was asked."))
        if c in ("correct",):
            pts.append(f"The model answer ({fm(s.get('parsed'))}) was correct.")
        elif c in ("wrong", "unparseable", "truncated"):
            pts.append(f"The model answered {fm(s.get('parsed'))} where the ground truth is {fm(s.get('ground_truth'))}: verdict {s.get('verdict')}.")
        elif c == "api_error":
            pts.append("The model call failed with a provider error; the run reported the error and substituted nothing.")
        pts.append("One task is an existence check, not evidence of a difficulty trend or of overall accuracy.")
    else:
        pts.append(f"Independent verification accepted {m['verified']} of {m['generated']} generated tasks ({fm(m['accept_rate'], 1, '%')}); {m['rejected']} were rejected and excluded from model evaluation.")
        if m["evaluated"]:
            pts.append(f"The model answered {m['correct']} of {m['evaluated']} evaluated tasks correctly ({m['accuracy']:.1f}%).")
            bad = {}
            for t, c in zip(tasks, m["cats"]):
                if c in ("wrong", "unparseable", "truncated"):
                    bad[_dims(t)] = bad.get(_dims(t), 0) + 1
            if bad:
                top = max(bad, key=bad.get)
                pts.append(f"Observed failure pattern: most incorrect answers occurred in the {top} dimension ({bad[top]} of {m['wrong'] + m['unparseable'] + m['truncated']}); this is descriptive for this sample.")
        else:
            pts.append("No task was evaluated by a model, so no accuracy is reported.")
        if m["api_error"] or m["run_failed"]:
            pts.append(f"{m['api_error']} provider error(s) and {m['run_failed']} pipeline failure(s) occurred; they are reported separately and excluded from accuracy.")
    out += [R("<br/>".join(f"&bull; {esc(p)}" for p in pts), "body"), P("Scientific findings supported by this experiment", "h3"),
            P("The verifier recovers each answer from pixels only, independently of the specification, which supports the claim that evaluated tasks have a trustworthy ground truth. "
              + ("Statistical claims about difficulty effects are supported only by the stored 750-task benchmark (exact McNemar with Holm correction), not by this run." if not single else
                 "No statistical claim is made from a single task."), "body"),
            P("Known methodological limitations", "h3"),
            R("<br/>".join("&bull; " + esc(x) for x in (
                "Charts are synthetic bar charts; results do not automatically transfer to real-world charts.",
                "Verification uses engine-generated sidecar geometry for calibration; it is independent of the answer but not of the renderer.",
                "Model results depend on the prompt, sampling settings and provider version at the time of the run.",
                "Small samples give wide uncertainty; accuracy differences between small groups are not statistically supported without a test.",
                "Chart pixels can differ slightly across platforms (Matplotlib / FreeType builds); task identity does not.",
                "This report is assembled from the trace the browser collected; it did not re-run any task or call any model.")), "body"),
            P("Unavailable or incomplete results", "h3")]
    gaps = []
    if ctx["partial"]:
        gaps.append(ctx["partial_reason"])
    missing_img = sum(1 for t in tasks if not t["png"])
    if missing_img:
        gaps.append(f"Chart images were not retained for {missing_img} of {len(tasks)} tasks (report size budget); their measurements and results are still in the ledger.")
    if not m["lat"] and ctx["mode"] != "gemini":
        gaps.append("No inference latency or token usage exists because no live call was made in this mode.")
    if not single and not ctx.get("stored_cells"):
        gaps.append("No significance test was computed (see Section 08).")
    out.append(R("<br/>".join("&bull; " + esc(g) for g in gaps) if gaps else "None: every item requested for this report type was available.", "body"))
    return out


# ================================================================ assembly
def _repro_cmd(ctx) -> str:
    t = ctx["tasks"][0]
    s = t["summary"] or {}
    if ctx["single"] and s:
        return ("# task identity (any machine; prints the task id shown in this report)\n"
                "pip install git+https://github.com/Guten-Morgen1302/DialBench   # or: clone + pip install -e .\n"
                f"python -c \"from dialbench_web import service; t = service.make_full_task('{s.get('knob')}', {s.get('level')}, {s.get('seed')}, 'auto'); print(t['task_id'])\"\n\n"
                "# or replay the whole traced run against the website API\n"
                f"curl -N -X POST {SITE}/api/execute/stream -H 'content-type: application/json' \\\n"
                f"  -d '{{\"seed\": {s.get('seed')}, \"knob\": \"{s.get('knob')}\", \"level\": {s.get('level')}, \"mode\": \"none\"}}'")
    return ("# regenerate and verify the engine's benchmark suites with the CLI\n"
            "python -m dialbench generate --suite knobs --bases 5 --out demo_knobs\n"
            "python -m dialbench verify --out demo_knobs\npython -m dialbench repro --out demo_knobs\n\n"
            "# any single task of this run by its (dimension, level, seed) from the ledger\n"
            "python -c \"from dialbench_web import service; print(service.make_full_task('clutter', 2, 4003, 'auto')['task_id'])\"")


def _filename(ctx) -> str:
    date = datetime.fromtimestamp((ctx["epoch"] or 0) / 1000, timezone.utc).strftime("%Y%m%d-%H%M")
    part = "_PARTIAL" if ctx["partial"] else ""
    s = (ctx["tasks"][0]["summary"] or {})
    if ctx["single"]:
        name = f"DialBench_QuickRun_Seed{s.get('seed', 'x')}_{date}"
    else:
        n = len(ctx["tasks"])
        if ctx["bench"].get("dimension") and ctx["bench"]["dimension"] != "all":
            name = f"DialBench_{ctx['bench']['dimension'].title().replace('_', '')}_DifficultySweep_{n}Tasks_{date}"
        else:
            name = f"DialBench_{ {'gemini': 'Gemini', 'replay': 'Recorded', 'none': 'VerifyOnly'}.get(ctx['mode'], 'Mixed') }_Benchmark_{n}Tasks_{date}"
    return re.sub(r"[^A-Za-z0-9_.\-]", "", name + part) + ".pdf"


def parse(data: dict) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("tasks"), list) or not data["tasks"]:
        raise ReportError("no execution data to report")
    if len(data["tasks"]) > MAX_TASKS:
        raise ReportError(f"too many tasks (max {MAX_TASKS})")
    tasks = []
    for i, tk in enumerate(data["tasks"]):
        ev = tk.get("events") if isinstance(tk, dict) else None
        if not isinstance(ev, list) or not ev:
            raise ReportError("each task needs a non-empty events list")
        tasks.append(_task(i, ev))
    if not any(t["summary"] or t["chart"] for t in tasks):
        raise ReportError("the run produced no chart or summary yet")
    _attach_images(tasks)
    return {"tasks": tasks}


def build(data: dict, build_info: dict | None = None) -> tuple[bytes, str]:
    ctx = parse(data)
    tasks = ctx["tasks"]
    bench = data.get("benchmark") if isinstance(data.get("benchmark"), dict) else {}
    single = data.get("kind") != "benchmark"
    ctx.update(single=single, bench=bench, partial=bool(data.get("partial")), commit=(build_info or {}).get("commit"))
    requested = int(bench.get("n") or len(tasks)) if not single else 1
    ctx["m"] = metrics(tasks, requested)
    ctx["cats"] = ctx["m"]["cats"]
    ctx["partial_reason"] = ""
    if not single and (len(tasks) < requested or ctx["partial"]):
        ctx["partial"] = True
        ctx["partial_reason"] = f"The benchmark was stopped or interrupted after {len(tasks)} of {requested} requested tasks; results cover only the completed tasks."
    elif ctx["partial"]:
        ctx["partial_reason"] = "Exported before the run completed."
    t0 = tasks[0]
    ctx["mode"] = data.get("mode") or t0["mode"]
    ctx["epoch"] = t0["epoch"] or data.get("started_epoch_ms")
    ctx["run_id"] = t0["run_id"] if single else f"bench-{hashlib.sha1(''.join(str(t['run_id']) for t in tasks).encode()).hexdigest()[:10]}"
    ctx["rid"] = f"DB-{datetime.fromtimestamp((ctx['epoch'] or 0) / 1000, timezone.utc).strftime('%Y%m%d')}-{hashlib.sha1(str(ctx['run_id']).encode()).hexdigest()[:6].upper()}"
    mdl = {(t["summary"] or {}).get("model", {}) and (t["summary"] or {}).get("model", {}).get("model") for t in tasks} - {None, ""}
    ctx["model_id"] = ", ".join(sorted(map(str, mdl))) or "none (no model asked)"
    ctx["duration_ms"] = _num(bench.get("elapsed_ms")) if not single and _num(bench.get("elapsed_ms")) else (
        (t0["summary"] or {}).get("total_ms") if single else sum((t["summary"] or {}).get("total_ms") or 0 for t in tasks))
    ctx["tasks_text"] = "1 (single task)" if single else f"{len(tasks)} completed of {requested} requested"
    ctx["repro_cmd"] = _repro_cmd(ctx)
    order = sorted(range(len(tasks)), key=lambda i: (ctx["cats"][i] in ("correct", "not_evaluated"), i))
    withimg = [i for i in range(len(tasks)) if tasks[i]["png"]]
    firsts = [i for i in withimg if ctx["cats"][i] in ("correct", "not_evaluated")][:3]
    probs = [i for i in withimg if ctx["cats"][i] not in ("correct", "not_evaluated")][:MAX_FEATURED - len(firsts)]
    ctx["featured"] = [tasks[i] for i in sorted(set(firsts + probs))][:MAX_FEATURED] or [tasks[0]]
    ctx["fail_detail"] = [t for t, c in zip(tasks, ctx["cats"]) if c not in ("correct", "not_evaluated")][:MAX_FAIL_DETAIL]
    ctx["math_task"] = next((t for t in ctx["featured"] if t["verification"]), next((t for t in tasks if t["verification"]), None))
    ctx["stored_cells"] = None
    if not single and ctx["mode"] == "replay":
        try:
            from dialbench_web import benchmark
            ctx["stored_cells"] = [c for c in benchmark.summary()["cells"] if c.get("b") is not None and c.get("p") is not None]
            ctx["stored_cells"].sort(key=lambda c: c["p"])
        except Exception:  # noqa: BLE001
            ctx["stored_cells"] = None
    story = sec_cover(ctx)
    for fn in (sec_summary, sec_config, sec_architecture, sec_visual, sec_math, sec_model, sec_analytics, sec_failures, sec_trace, sec_repro, sec_conclusion):
        if fn is sec_analytics and single:
            continue
        if fn is sec_failures and single and ctx["cats"][0] in ("correct", "not_evaluated"):
            continue
        part = fn(ctx)
        story += [CondPageBreak(75 * mm)] + part if fn in (sec_summary, sec_config, sec_architecture, sec_repro, sec_conclusion) else part
    buf = io.BytesIO()
    doc = Doc(buf, pagesize=A4, title=f"DialBench Report {ctx['rid']}", author="Team ConsoleLog", subject="DialBench Visual Intelligence Benchmark Report",
              creator="DialBench", leftMargin=MARGIN_X, rightMargin=MARGIN_X, topMargin=22 * mm, bottomMargin=18 * mm)
    doc._rid = ctx["rid"]
    full = Frame(0, 0, 210 * mm, 297 * mm, leftPadding=24 * mm, rightPadding=24 * mm, topPadding=0, bottomPadding=20 * mm, id="cover")
    body = Frame(MARGIN_X, 18 * mm, CONTENT_W, 297 * mm - 22 * mm - 18 * mm, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="body")
    doc.addPageTemplates([PageTemplate(id="cover", frames=[full], onPage=_cover_page), PageTemplate(id="body", frames=[body], onPage=_body_page)])
    doc.build(story, canvasmaker=_make_canvas(ctx["rid"]))
    return buf.getvalue(), _filename(ctx)


def inflate(raw: bytes, limit: int = 24_000_000) -> bytes:
    """Gunzip with a hard output cap (a request body is untrusted)."""
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    out = d.decompress(raw, limit + 1)
    if len(out) > limit or d.unconsumed_tail:
        raise ReportError("report data too large")
    return out

"""Single-file offline HTML report: no scripts, no external requests, images inlined."""

from __future__ import annotations

import base64
import html
import json
from pathlib import Path

from dialbench.analyze import NOT_TESTABLE, analyze_model, collect, first_significant_drop, headline
from dialbench.knobs import LEVELS
from dialbench.providers import DEFAULT_PRICES

ORDER = ["category_count", "value_gap", "color_similarity", "clutter", "axis_mode", "deception"]
MODEL_NOTE = {"mock": "synthetic reference curve (assumed accuracies, not a model)"}
COLORS = {"gemini": "#1f77b4", "mock": "#888888"}


def _viridis(x: float) -> tuple[str, str]:
    from matplotlib import colormaps

    r, g, b, _ = colormaps["viridis"](max(0.0, min(1.0, x)))
    text = "#fff" if 0.299 * r + 0.587 * g + 0.114 * b < 0.55 else "#111"
    return "#%02x%02x%02x" % (int(r * 255), int(g * 255), int(b * 255)), text


def _label(knob: str, lv: int) -> str:
    v = LEVELS[knob][lv]
    short = {"strongly_truncated": "strong", "truncated": "trunc"}
    return f"{v:g}" if isinstance(v, (int, float)) else short.get(v, str(v).replace("_", " "))


def _pct(x) -> str:
    return "–" if x is None else f"{x:.0%}"


def _heatmap(model: str, cells: dict) -> str:
    rows = []
    for knob in ORDER:
        lvls = sorted(lv for (k, lv) in cells if k == knob)
        if not lvls:
            continue
        tds = []
        for lv in range(5):
            c = cells.get((knob, lv))
            if c is None or c["accuracy"] is None:
                tds.append('<td class="empty"></td>')
                continue
            bg, fg = _viridis(c["accuracy"])
            star = "*" if c["status"] == "significant drop" else ""
            tip = html.escape(f"{knob} level {lv} ({_label(knob, lv)}): {c['correct']}/{c['n']} correct")
            tds.append(f'<td style="background:{bg};color:{fg}" title="{tip}">{c["accuracy"]:.0%}{star}'
                       f'<small>{_label(knob, lv)}</small></td>')
        rows.append(f"<tr><th>{knob.replace('_', ' ')}</th>{''.join(tds)}</tr>")
    head = "".join(f"<th>level {i}</th>" for i in range(5))
    return f'<table class="heat"><tr><th></th>{head}</tr>{"".join(rows)}</table>'


def _curves(analyses: dict) -> str:
    out = []
    for knob in ORDER:
        if not any((knob, 0) in cells for cells in analyses.values()):
            continue
        w, h, pad = 220, 150, 28
        nlv = max(lv for cells in analyses.values() for (k, lv) in cells if k == knob) + 1
        sx = lambda lv: pad + (w - pad - 10) * (lv / max(1, nlv - 1))  # noqa: E731
        sy = lambda a: h - 22 - (h - 40) * a  # noqa: E731
        parts = [f'<rect x="{pad}" y="{sy(1):.0f}" width="{w - pad - 10}" height="{h - 40}" fill="#fafafa" stroke="#ddd"/>']
        for g in (0, 0.5, 1):
            parts.append(f'<text x="2" y="{sy(g) + 4:.0f}" font-size="9" fill="#666">{g:.0%}</text>')
        for lv in range(nlv):
            parts.append(f'<text x="{sx(lv):.0f}" y="{h - 8}" font-size="9" fill="#666" text-anchor="middle">{_label(knob, lv)}</text>')
        for model, cells in analyses.items():
            pts = [(lv, cells[(knob, lv)]) for lv in range(nlv) if (knob, lv) in cells and cells[(knob, lv)]["accuracy"] is not None]
            if not pts:
                continue
            dash = ' stroke-dasharray="4 3"' if model == "mock" else ""
            col = COLORS.get(model, "#333")
            parts.append(f'<polyline fill="none" stroke="{col}" stroke-width="2"{dash} points="'
                         + " ".join(f"{sx(lv):.1f},{sy(c['accuracy']):.1f}" for lv, c in pts) + '"/>')
            for lv, c in pts:
                sig = c["status"] == "significant drop"
                parts.append(f'<circle cx="{sx(lv):.1f}" cy="{sy(c["accuracy"]):.1f}" r="3.5" stroke="{col}" '
                             f'fill="{col if sig else "#fff"}"/>')
        out.append(f'<figure><svg viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
                   f'aria-label="accuracy by level for {knob}">{"".join(parts)}</svg><figcaption>{knob.replace("_", " ")}</figcaption></figure>')
    return "".join(out)


def _stats_table(model: str, cells: dict) -> str:
    rows = []
    for (knob, lv), c in sorted(cells.items(), key=lambda kv: (ORDER.index(kv[0][0]), kv[0][1])):
        if lv == 0:
            continue
        ph = "–" if c["p_holm"] is None else f"{c['p_holm']:.4f}"
        praw = "–" if c["p"] is None else f"{c['p']:.4f}"
        cls = "sig" if c["status"] == "significant drop" else ("na" if c["status"] == NOT_TESTABLE else "")
        diff = "–" if c["diff"] is None else f"{c['diff'] * 100:+.1f} pts"
        rows.append(f'<tr class="{cls}"><td>{knob.replace("_", " ")}</td><td>{lv} ({_label(knob, lv)})</td>'
                    f'<td>{c["pairs"]}</td><td>{c["b"]}/{c["c"]}</td><td>{diff}</td><td>{praw}</td><td>{ph}</td>'
                    f'<td>{html.escape(c["status"])}</td></tr>')
    return ('<table class="stats"><tr><th>knob</th><th>level vs level 0</th><th>pairs</th><th>worse/better</th>'
            '<th>change</th><th>p (exact)</th><th>p (Holm)</th><th>result</th></tr>' + "".join(rows) + "</table>")


def _img(path: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()


def _hero(data: dict) -> str:
    tasks, models = data["tasks"], data["models"]
    bases = sorted({b for (k, lv, b) in tasks if k == "deception"})
    if not bases:
        return ""

    def fooled(b: int) -> int:
        return sum(1 for m in models.values() if m.get((("deception"), 2, b), {}).get("verdict") == "wrong")

    base = max(bases, key=lambda b: (fooled(b), -b))
    honest, strong = tasks[("deception", 0, base)], tasks[("deception", 2, base)]
    q = honest["question"]
    vis = strong["knob"]["visual_ratio"]

    def answers(level: int) -> str:
        items = []
        for name, m in models.items():
            r = m.get(("deception", level, base))
            if r:
                reply = (r["reply"].strip().splitlines() or [""])[-1]
                said = f"{html.escape(reply[:60])} " if reply else ""
                items.append(f"<li><b>{html.escape(name)}</b>: {said}({r['verdict']})</li>")
        return "<ul>" + "".join(items) + "</ul>"

    def side(t: dict, title: str, level: int) -> str:
        return (f'<div><h4>{title}</h4><img alt="{title}" src="{_img(Path(t["dir"]) / t["image"])}" width="380">'
                f"{answers(level)}</div>")

    return (f'<section><h2>Same data, two charts</h2><p class="q">{html.escape(q["text"].split(" End your")[0])} '
            f'<b>Truth: {q["answer"]:.2f}</b>. The strongly truncated chart makes the bars look {vis:.2f} times apart.</p>'
            f'<div class="pair">{side(honest, "Honest axis (starts at 0)", 0)}{side(strong, "Truncated axis (misleading)", 2)}</div></section>')


def _spend(dirs: list[Path]) -> tuple[float, int]:
    cost, calls = 0.0, 0
    for d in dirs:
        p = d / "results_gemini.jsonl"
        if not p.exists():
            continue
        for line in p.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if "input_tokens" in r:
                calls += 1
                cost += (r["input_tokens"] * DEFAULT_PRICES["input_per_mtok"] + r["output_tokens"] * DEFAULT_PRICES["output_per_mtok"]) / 1e6
    return cost, calls


def _findings(analyses: dict) -> str:
    items = []
    for model, cells in analyses.items():
        if model == "mock":
            continue
        strong, weak, flat = [], [], []
        for knob in ORDER:
            lv = sorted(l for (k, l) in cells if k == knob)
            if not lv:
                continue
            drop = first_significant_drop(cells, knob)
            accs = [cells[(knob, l)]["accuracy"] for l in lv if cells[(knob, l)]["accuracy"] is not None]
            if drop is not None:
                c = cells[(knob, drop)]
                weak.append(f"<b>{knob.replace('_', ' ')}</b>: first significant drop at level {drop} ({_label(knob, drop)}), "
                            f"{c['diff'] * 100:+.1f} points vs level 0 (Holm p={c['p_holm']:.4f}, {c['pairs']} pairs); "
                            f"accuracy across levels {', '.join(_pct(a) for a in accs)}")
            else:
                untested = sum(1 for l in lv if l > 0 and cells[(knob, l)]["status"] == NOT_TESTABLE)
                note = f" ({untested} level(s) {NOT_TESTABLE})" if untested else ""
                flat.append(f"<b>{knob.replace('_', ' ')}</b>: no significant drop; lowest accuracy {_pct(min(accs))}{note}")
        items.append(f"<h3>{html.escape(model)}</h3><p><b>Where it breaks</b></p><ul>{''.join(f'<li>{w}</li>' for w in weak) or '<li>nowhere we tested</li>'}</ul>"
                     f"<p><b>Where it holds</b></p><ul>{''.join(f'<li>{s}</li>' for s in flat) or '<li>nowhere we tested</li>'}</ul>")
    return "".join(items)


CSS = """
body{font:15px/1.5 system-ui,Segoe UI,sans-serif;max-width:980px;margin:24px auto;padding:0 16px;color:#222}
h1{font-size:26px;margin-bottom:4px} h2{margin-top:34px;border-bottom:1px solid #ddd;padding-bottom:4px}
.headline{font-size:19px;background:#f4f8fb;border-left:4px solid #1f77b4;padding:10px 14px;margin:14px 0}
table{border-collapse:collapse;margin:8px 0} th,td{padding:5px 9px;border:1px solid #e3e3e3;text-align:center;font-size:13px}
.heat td{min-width:84px;font-weight:600} .heat small{display:block;font-weight:400;opacity:.85;font-size:10px}
.heat th{background:#fafafa} td.empty{background:#f6f6f6}
.stats tr.sig td{background:#fdecea} .stats tr.na td{color:#888;background:#fafafa}
.curves{display:flex;flex-wrap:wrap;gap:10px} figure{margin:0} figcaption{text-align:center;font-size:12px;color:#555}
.pair{display:flex;gap:18px;flex-wrap:wrap} .pair img{border:1px solid #ccc} .q{background:#fafafa;padding:8px 12px}
.note{color:#666;font-size:13px} .legend span{margin-right:14px}
"""


def build_report(dirs: list[Path], out_path: Path) -> dict:
    data = collect(dirs)
    analyses = {m: analyze_model(v) for m, v in data["models"].items()}
    manifests = {}
    for d in dirs:
        mp = d / "manifest.json"
        if mp.exists():
            m = json.loads(mp.read_text(encoding="utf-8"))
            manifests[d.name] = (m["tasks_sha256"][:16], m["n_tasks"], m["metrics"]["agreement"], m["metrics"]["rejection_rate"])
    cost, calls = _spend(dirs)
    real = [m for m in analyses if m != "mock"]
    head = "".join(f'<div class="headline">{html.escape(headline(m, analyses[m]))}</div>' for m in real) or \
        '<div class="headline">No real-model results found; showing the synthetic mock curve only.</div>'
    heat = "".join(f"<h3>{html.escape(m)}{(' – ' + MODEL_NOTE[m]) if m in MODEL_NOTE else ''}</h3>{_heatmap(m, c)}" for m, c in analyses.items())
    legend = "".join(f'<span style="color:{COLORS.get(m, "#333")}">&#9632; {html.escape(m)}{" (dashed)" if m == "mock" else ""}</span>' for m in analyses)
    stats = "".join(f"<h3>{html.escape(m)}</h3>{_stats_table(m, c)}" for m, c in analyses.items() if m != "mock")
    prov = "".join(f"<li><code>{n}</code>: manifest {h}, {nt} tasks, verifier agreement {a:.1%}, rejection {r:.1%}</li>" for n, (h, nt, a, r) in manifests.items())
    doc = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>DialBench report</title><style>{CSS}</style></head><body>
<h1>DialBench: where do vision models stop reading charts correctly?</h1>
<p class="note">Every answer was re-derived from the image pixels by an independent verifier; each knob level is paired with the same chart at level 0.</p>
{head}
{_hero(data)}
<h2>Accuracy by knob level</h2><p class="note">Viridis scale, dark = low, yellow = high. * marks a significant drop after Holm correction. Cell caption is the knob value.</p>{heat}
<h2>Curves</h2><p class="legend">{legend}</p><div class="curves">{_curves(analyses)}</div>
<p class="note">Filled marker = significant drop (Holm-adjusted p &lt; 0.05); hollow = not significant or not testable.</p>
<h2>Findings</h2>{_findings(analyses)}
<h2>Paired tests</h2><p class="note">Exact McNemar test on discordant pairs, Holm correction across all testable cells of a model. Cells with fewer than 6 discordant pairs cannot reach p &lt; 0.05 and are labelled "{NOT_TESTABLE}". Thirty bases per knob means small effects stay undetected: "no significant change" is not "no change".</p>{stats}
<h2>Provenance</h2><ul>{prov}</ul>
<p class="note">Real-model calls in this report: {calls}; estimated spend ${cost:.2f} from token counts at owner-supplied, unverified prices (${DEFAULT_PRICES['input_per_mtok']}/M input, ${DEFAULT_PRICES['output_per_mtok']}/M output). The mock line is a deterministic synthetic reference, not a measured model.</p>
</body></html>"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8", newline="\n")
    return {"models": list(analyses), "calls": calls, "cost": cost, "analyses": analyses}

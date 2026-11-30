# The offline HTML report

`python -m dialbench report <run dirs> --out report.html` writes **one self-contained HTML file** (the committed example, [`examples/report.html`](../../examples/report.html), is about 52 KB). Source: [`dialbench/report.py`](../../dialbench/report.py).

**Offline guarantees** (checked on the committed file): 0 `<script>` tags, 0 `http(s)` references, 0 external `src` or `href`. Charts are inline SVG; the two sample chart images are embedded as base64.

## Anatomy

<p align="center">
  <img src="../assets/report-honest-vs-truncated.png" alt="Report section: same data, two charts" width="88%">
</p>

| # | Section | What it shows | Built by |
|---|---|---|---|
| 1 | Headline | One callout per real model: honest vs deceptive accuracy, or a significant gap | `analyze.headline` |
| 2 | **Same data, two charts** | The deceptive base where the most models went wrong at the strongest truncation (ties go to the lowest base): the honest and the truncated chart side by side, the question, the truth, the visual ratio the bars suggest, and each model's reply and verdict | `_hero` |
| 3 | **Accuracy by knob level** | One heatmap per model: rows are knobs, columns are levels 0 to 4, viridis scale (dark low, yellow high), `*` marks a significant drop after Holm, the small caption is the knob value, hover shows `correct/n` | `_heatmap` |
| 4 | **Curves** | One small SVG per knob: accuracy by level, mock dashed grey, each real model solid; filled marker means a significant drop | `_curves` |
| 5 | **Findings** | Per real model: "where it breaks" (first significant drop, points, Holm p, pairs, accuracy across levels) and "where it holds" (lowest accuracy, number of levels not testable) | `_findings` |
| 6 | **Paired tests** | One row per (knob, level) versus level 0: pairs, worse/better counts, change in points, exact p, Holm p, result; significant rows are tinted, not-testable rows are greyed | `_stats_table` |
| 7 | Provenance | Each run directory with its manifest hash, task count, verifier agreement and rejection; number of real calls and estimated spend | `build_report` |

```mermaid
flowchart LR
    D["run directories<br/>(tasks, manifest, results)"] --> C["analyze.collect"]
    C --> A["analyze.analyze_model<br/>per model"]
    A --> H["headline"]
    A --> HM["heatmap"]
    A --> CU["SVG curves"]
    A --> F["findings"]
    A --> ST["paired-tests table"]
    C --> HE["honest vs deceptive hero<br/>(base64 PNGs)"]
    D --> PR["provenance"]
    H --> OUT["report.html"]
    HM --> OUT
    CU --> OUT
    F --> OUT
    ST --> OUT
    HE --> OUT
    PR --> OUT
```

## Screens

The heatmaps: the mock grid is a labelled synthetic reference; the Gemini grid is the real sweep.

<p align="center">
  <img src="../assets/report-heatmaps.png" alt="Report heatmaps for mock and gemini" width="70%">
</p>

The curves and the findings:

<p align="center">
  <img src="../assets/report-curves.png" alt="Report accuracy curves" width="88%">
</p>
<p align="center">
  <img src="../assets/report-findings.png" alt="Report findings" width="88%">
</p>

The paired tests, where "not testable at this n" is shown instead of a false "no effect":

<p align="center">
  <img src="../assets/report-paired-tests.png" alt="Report paired tests table" width="70%">
</p>

## Design choices

- **No scripts, no network** ([ADR-0007](../decisions/0007-offline-single-file-report.md)): it opens from an attachment or a USB stick and can be audited by reading it.
- **Honesty is built into the wording.** The mock model's heading says "synthetic reference curve (assumed accuracies, not a model)"; the paired-tests note says that cells with fewer than 6 discordant pairs cannot reach p < 0.05 and that "no significant change" is not "no change"; the provenance note says prices are owner-supplied and unverified.
- **Color is never the only carrier of meaning.** Every heatmap cell prints its percentage and level value; significant drops get a star and a tinted table row.
- **Basic accessibility**: each SVG chart has `role="img"` and an `aria-label`, images have `alt` text, text uses `system-ui` with a readable size, and the layout is a single column up to 980 px. It has not been audited against WCAG.
- **Interactivity is limited by design**: hover tooltips (`title`) on heatmap cells only. There is no filtering or zooming.

## Rebuilding the committed report

The report's inputs can be rebuilt from seeds plus the committed Gemini logs (no API key needed):

```bash
python -m dialbench generate --suite knobs     --out out_knobs
python -m dialbench generate --suite deceptive --out out_d
python -m dialbench verify --out out_knobs
python -m dialbench verify --out out_d
cp examples/results/out_knobs_results_gemini.jsonl out_knobs/results_gemini.jsonl
cp examples/results/out_d_results_gemini.jsonl     out_d/results_gemini.jsonl
python -m dialbench run --model mock --out out_knobs
python -m dialbench run --model mock --out out_d
python -m dialbench report out_knobs out_d --out report.html
```

**Result of doing exactly this** (2026-11-30, Windows, a fresh virtual environment, latest dependencies): every number, table, heading and sentence in the rebuilt file is **identical** to `examples/report.html` (23,246 characters of text outside the embedded images). The two embedded chart PNGs differ at the byte level (about 0.6% of pixels, consistent with text anti-aliasing differences between library versions), so the files are not byte-for-byte equal. This matches the statement in [reproducibility](../operations/reproducibility.md) that outcomes reproduce while PNG bytes are not guaranteed to.

Related: [statistics](../architecture/statistics.md), [file formats](../api/file-formats.md).

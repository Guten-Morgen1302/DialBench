# File formats

Everything DialBench writes is plain text or PNG in one **run directory** (`--out`), plus an optional SQLite file. JSONL files are written with sorted keys, compact separators and `\n` line endings; `manifest.json` is written indented with sorted keys. Keys are sorted so files are stable across runs and platforms.

## Layout

```text
<run dir>/
├── config.json            suite, seed0, count or bases (what `repro` regenerates from)
├── tasks.jsonl            one row per task (see below)
├── images/<task_id>.png   the chart the model sees (800 x 600)
├── twins/<task_id>.png    clean twins (knob suites; used for color and clutter)
├── verification.jsonl     one row per task: what the verifier found
├── rejections.jsonl       the tasks that were dropped or disagreed
├── manifest.json          hash and metrics
├── results.jsonl          mock model verdicts
├── results_gemini.jsonl   Gemini verdicts
└── cache.sqlite           Gemini answer cache and spend ledger
```

## Relationships

```mermaid
erDiagram
    CONFIG ||--|{ TASK : "generates"
    TASK ||--o| TWIN : "appearance-only knobs"
    TASK ||--|| VERIFICATION : "verify"
    VERIFICATION ||--o| REJECTION : "dropped or disagreed"
    TASK ||--o| RESULT_MOCK : "run mock"
    TASK ||--o| RESULT_GEMINI : "run gemini"
    VERIFICATION }|--|| MANIFEST : "summarized in"
    RESULT_GEMINI }o--o| CACHE_CALL : "reply stored in cache.sqlite"
    TASK {
        string task_id PK
        int seed
        object spec
        object question
        object knob
        object sidecar
        string image
    }
    VERIFICATION {
        string task_id FK
        string status
        bool agree
        bool degraded_agree
    }
    MANIFEST {
        string tasks_sha256
        int n_tasks
        object metrics
    }
```

## `config.json`

```json
{"suite": "knobs", "seed0": 0, "bases": 5}
```

Slice suite: `{"suite": "slice", "seed0": 0, "count": 200}`.

## `tasks.jsonl`

One JSON object per line.

| Field | Type | Meaning |
|---|---|---|
| `task_id` | string (16 hex) | Hash of the canonical spec, question and knob metadata |
| `seed` | int | Base seed |
| `spec` | object | `family` (`bar` or `deceptive_bar`), `labels`, `values`, `seed`, optional `style` (`axis_mode`, `legend`, `colors`, `clutter`, `gridlines`, `trunc_frac`) |
| `question` | object | `qtype`, `text`, `answer`, and `label` / `a` / `b` depending on the type |
| `knob` | object (knob suites) | `name`, `level`, `value`, `base`; plus `realized_delta_e` (color) or `visual_ratio` (deception) |
| `sidecar` | object | Renderer hints: see below |
| `image` | string | Relative path of the PNG |
| `twin` | object (color and clutter) | `{"image": "twins/<id>.png", "sidecar": {...}}` |

### `sidecar`

```json
{
  "width": 800, "height": 600,
  "axis": {"scale": "linear", "truncated": false,
           "ticks": [{"value": 0.0, "y_px": 528.0}, {"value": 20.0, "y_px": 429.6}]},
  "bars": [{"index": 0, "label": "Papaya", "x0": 108.065, "x1": 186.645, "color": [31, 119, 180]}]
}
```

`y_px` is the row of a tick measured from the top of the image. The verifier **never receives `spec.values` or `question.answer`**, only this sidecar and the image.

### Question types

| `qtype` | Extra fields | `answer` |
|---|---|---|
| `argmax` | | label |
| `read_value` | `label` | number |
| `compare_two` | `a`, `b` | label |
| `ratio` | `a`, `b` | number (4 decimals) |

## `verification.jsonl`

| Field | Meaning |
|---|---|
| `task_id`, `qtype`, `n` | Identity, question type, number of bars |
| `status` | `ok`, `dropped` or `axis_mismatch` |
| `reason` | `null`, or `ambiguity`, `unseparable`, `no_axis_detected`, `tick_mismatch`, `zero_tick_off_baseline`, `bar_off_baseline` |
| `agree` | `true`, `false`, or `null` when dropped |
| `answer`, `recovered` | The verifier's answer and the value it recovered for each bar |
| `knob`, `level`, `base` | Knob suites only |
| `degraded_agree` | Knob suites: did the tolerant reader also agree on the image the model sees? |
| `margin_px` | Pixel gap behind an `argmax` or `compare_two` decision |

A task is **kept** (sent to models) when `status == "ok"` and `agree == true`.

## `rejections.jsonl`

The same fields as `verification.jsonl` plus `seed` and `spec_answer`, for every task that was dropped or whose verifier answer disagreed. A rejection never changes the spec answer (tested).

## `manifest.json`

```json
{
  "schema_version": 1,
  "tasks_sha256": "190009d245f5c2a8...",
  "n_tasks": 90,
  "metrics": {
    "generated": 90, "dropped": 0, "answered": 90, "disagreements": 0,
    "agreement": 1.0, "itt_agreement": 1.0, "rejection_rate": 0.0,
    "by_n_categories": {"6": {"generated": 90, "dropped": 0, "disagree": 0}},
    "by_question_type": {"ratio": {"generated": 90, "dropped": 0, "disagree": 0}},
    "by_knob_level": {"deception": {"0": {"generated": 30, "dropped": 0, "disagreements": 0,
        "agreement": 1.0, "rejection_rate": 0.0, "degraded_agreement": 1.0,
        "median_margin_px": null, "task_limited": false}}},
    "pairs": {"deception": {"1": {"pairs": 30, "usable": 30, "excluded": 0}}}
  }
}
```

`tasks_sha256` is the SHA-256 of one canonical record per task (spec, question, knob fields and the verifier outcome), newline-joined. The manifest is reproduced bit-for-bit by `repro`. More: [operations/reproducibility.md](../operations/reproducibility.md).

## `results.jsonl` (mock)

```json
{"task_id": "b00cd46c1e5723ad", "qtype": "compare_two", "n": 6, "model": "mock", "verdict": "correct", "knob_level": "clutter:4"}
```

## `results_gemini.jsonl`

| Field | Meaning |
|---|---|
| `task_id`, `qtype`, `n` | Identity |
| `verdict` | `correct`, `wrong`, `unparseable`, `truncated`, `empty_reply` or `failed_call` |
| `reply` | First 300 characters of the model reply |
| `input_tokens`, `output_tokens` | Token counts (output includes thinking tokens) |
| `cached` | `true` when served from the cache |
| `fooled` | Deceptive ratio tasks only: a wrong answer within tolerance of the misleading visual ratio |

## `report.html`

One self-contained HTML file: no `<script>`, no external requests, charts as inline SVG, chart images as base64. See [frontend/report.md](../frontend/report.md).

Related: [database / storage model](../database/README.md), [data flow](../architecture/data-flow.md).

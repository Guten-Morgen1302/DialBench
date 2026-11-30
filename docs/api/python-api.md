# Python API

The package is importable as `dialbench`. There is no stability promise beyond the hackathon release; the functions below are the ones the CLI itself uses.

## Quick example

This script generates a task, verifies it from pixels, then runs a tiny end-to-end pipeline. It was run as written.

```python
import io
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from dialbench import pipeline
from dialbench.knobs import make_task
from dialbench.questions import question_for_verifier
from dialbench.render import render
from dialbench.verify import agrees, axis_span, verify_task


def main():
    # 1. One task: clutter knob, hardest level, base seed 4000
    task = make_task("clutter", 4, base_seed=4000)
    spec, q = task["spec"], task["question"]

    # 2. Render the chart the model would see, and its clean twin
    png, sidecar = render(spec)
    clean_png, clean_sidecar = render(spec, clean=True)

    # 3. Verify from pixels, without giving the verifier the answer
    img = np.asarray(Image.open(io.BytesIO(clean_png)).convert("RGB"))
    res = verify_task(img, clean_sidecar, question_for_verifier(q))
    print(res.status, res.answer, "truth:", q["answer"],
          "agree:", agrees(q, res.answer, q["answer"], axis_span(clean_sidecar)))
    # ok Berry truth: Berry agree: True

    # 4. The whole pipeline on a small suite
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "run"
        rows = pipeline.generate_knobs(out, bases=2)
        manifest = pipeline.verify_all(out)
        print(len(rows), manifest["metrics"]["agreement"], pipeline.gates_pass(manifest["metrics"]))
        # 44 1.0 True
        print(pipeline.run_model(out, "mock")["evaluated"], pipeline.repro(out)[0])
        # 44 True


if __name__ == "__main__":   # required on Windows: generation and repro use a process pool
    main()
```

> **Windows and macOS:** generation and `repro` use a `ProcessPoolExecutor`. A script that calls them must be guarded by `if __name__ == "__main__":`, otherwise the worker processes re-import it and fail with `BrokenProcessPool`.

## Module reference

### Truth: `dialbench.spec`, `dialbench.questions`

| Function | Purpose |
|---|---|
| `spec.derive_seed(base, field) -> int` | Per-field seed: first 8 bytes of SHA-256 of `"{base}:{field}"` |
| `spec.make_spec(seed) -> SceneSpec` | Slice-suite scene: 3 to 8 bars, values 5 to 100, labels from a 30-word list |
| `spec.SceneSpec` | Frozen dataclass: `family`, `labels`, `values`, `seed`, `style`; methods `to_dict()`, `canonical_json()`, `spec_hash()` |
| `spec.spec_from_dict(d)` | Inverse of `to_dict()` |
| `questions.make_question(spec) -> dict` | Slice-suite question (`argmax`, `read_value` or `compare_two`) with its exact answer |
| `questions.build_question(qtype, labels, values, ...) -> dict` | Exact question and answer for the knob suites (also `ratio`) |
| `questions.question_for_verifier(q) -> dict` | The question without `answer` |

### Difficulty: `dialbench.knobs`

| Name | Purpose |
|---|---|
| `KNOBS`, `ORDERED`, `DECEPTIVE`, `LEVELS` | Knob names and their level values |
| `make_task(knob, level, base_seed) -> dict` | Returns `{"spec", "question", "knob"}`; `level` indexes `LEVELS[knob]` |
| `count_values`, `gap_values`, `deception_values` | Value generators that preserve the pair invariants |

### Rendering: `dialbench.render`

| Function | Purpose |
|---|---|
| `render(spec, clean=False, fault_tick_shift_px=0.0, fault_sidecar_shift_px=0.0) -> (png_bytes, sidecar)` | Deterministic 800x600 chart. `clean=True` renders the verifier's clean twin. The two `fault_*` arguments exist only for fault-injection tests |
| `y_scale(vmax, vmin, truncated, frac) -> (ymin, ymax, step)` | The axis range rule, shared by the generator and the knob code |

### Verification: `dialbench.verify`

| Function | Purpose |
|---|---|
| `verify_task(arr, sidecar, question, tolerant=False) -> VerifyResult` | Re-derive the answer. `VerifyResult.status` is `ok`, `dropped` or `axis_mismatch`; also `reason`, `answer`, `recovered`, `margin_px` |
| `detect_axis(arr)` | Left spine, tick rows and baseline from pixels |
| `agrees(question, verifier_answer, truth, span) -> bool` | Tolerance rules per question type |
| `numeric_tolerance`, `ratio_tolerance`, `axis_span` | Tolerance helpers |

### Orchestration: `dialbench.pipeline`

| Function | Purpose |
|---|---|
| `generate(out, count, seed0=0)` | Slice suite |
| `generate_knobs(out, bases=30, seed0=0, workers=None, suite="knobs")` | Knob or deceptive suite (`suite="deceptive"`) |
| `verify_all(out) -> manifest` | Verify every task, write `verification.jsonl`, `rejections.jsonl`, `manifest.json` |
| `gates_pass(metrics) -> bool` | Overall and per-level quality gates |
| `run_model(out, "mock") -> dict` | Offline mock run, writes `results.jsonl` |
| `repro(out) -> (ok, recorded, fresh)` | Regenerate and compare manifest hashes |
| `compute_metrics`, `level_stats`, `pair_stats` | The numbers inside the manifest |

### Model evaluation

| Function / class | Purpose |
|---|---|
| `providers.GeminiAdapter(model, api_key, client=None, max_retries=2, sleep=time.sleep)` | REST adapter; `call(prompt, image_png, temperature=0.0, max_tokens=2048) -> ModelResponse` |
| `providers.call_cost(resp, prices)` | USD cost from token counts |
| `runner.run_real(out, adapter, limit, budget, repeat_index=0, temperature=0.0, max_tokens=2048, prices=..., on_progress=None, workers=1) -> dict` | Cached, spend-capped run; writes `results_<adapter.name>.jsonl` |
| `cache.Cache(path)` | SQLite answer cache: `get`, `put`, `total_spend`, `count`, `close` |
| `normalize.score(question, truth, reply, labels, span) -> "correct" \| "wrong" \| "unparseable"` | Parse the `ANSWER:` line and score it |
| `mock.mock_reply(task) -> str` | Deterministic synthetic reply |
| `env.load_dotenv`, `env.scrub` | `.env` loader and secret scrubbing |

### Analysis: `dialbench.analyze`, `dialbench.report`

| Function | Purpose |
|---|---|
| `analyze.mcnemar_exact(b, c) -> float` | Exact two-sided McNemar p |
| `analyze.holm(pvalues) -> list[float]` | Holm-adjusted p-values |
| `analyze.collect(dirs)` | Join tasks and results per model |
| `analyze.analyze_model(verdicts) -> dict` | Per-(knob, level) accuracy, counts, p, Holm p, status |
| `analyze.headline(model, cells) -> str` | Honest-vs-deceptive summary line |
| `report.build_report(dirs, out_path) -> dict` | Write the single-file HTML report |

Note the default `max_tokens` is 2048 in `run_real` but **8192 in the CLI**; the CLI value is the one used for the committed sweep (thinking tokens count as output, and 2048 and 4096 truncated some replies).

Related: [file formats](file-formats.md), [backend module map](../backend/README.md).

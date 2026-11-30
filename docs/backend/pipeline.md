# Pipeline: generate, verify, gates, manifest, repro

Source: [`dialbench/pipeline.py`](../../dialbench/pipeline.py).

## Constants

| Name | Value | Meaning |
|---|---|---|
| `SCALES` | smoke 50, slice 200, full 1710 | Task counts for the slice suite |
| `KNOB_BASES` | 30 | Default paired bases per knob |
| `AGREEMENT_TARGET` | 0.99 | Minimum verifier agreement |
| `REJECTION_CAP` | 0.15 | Maximum share of dropped tasks |
| `DEGRADED_FLOOR` | 0.95 | Below this, a knob level is `task_limited` |

## Generation

- **Slice suite** (`generate`): one task per seed `seed0 .. seed0 + count - 1`, rendered sequentially.
- **Knob and deceptive suites** (`generate_knobs`): one job per `(knob, base)` with `base_seed = seed0 + 1000 x (knob index + 1) + b`. Jobs run in a `ProcessPoolExecutor` (up to `min(8, cpu_count)` workers, used when there are more than 4 jobs) and results are collected with `ex.map`, which **preserves job order**, so the output file does not depend on scheduling.
- Each job renders every level of its knob. Appearance-only knobs (`APPEARANCE_ONLY = {color_similarity, clutter}`) also render a clean twin.
- `task_id` = first 16 hex of SHA-256 over canonical spec + question (+ knob metadata).

## Verification

```mermaid
flowchart TD
    A["for each task"] --> B["question_for_verifier: drop the answer"]
    B --> C{"has a clean twin?"}
    C -->|yes| D["gate: verify_task on the twin (strict)<br/>degraded: verify_task on the shown image (tolerant)"]
    C -->|no| E["gate: verify_task on the shown image (strict)"]
    D --> F["agree = verifier answer matches spec answer"]
    E --> F
    F --> G["write a verification row;<br/>if dropped or disagreed, also a rejection row"]
    G --> H["compute_metrics"]
    H --> I["canonical records (spec, question, knob, outcome)"]
    I --> J["SHA-256 of the newline-joined records = tasks_sha256"]
    J --> K["manifest.json"]
```

`_agree_for` returns `None` for a dropped task (no answer to compare), `False` for an `axis_mismatch`, and the tolerance check otherwise. A task is *kept* when `status == "ok"` and `agree is True`.

### Metrics in the manifest

- Overall: `generated`, `dropped`, `answered`, `disagreements`, `agreement` (over answered), `itt_agreement` (over generated) and `rejection_rate`.
- `by_n_categories`, `by_question_type`: counts for slicing.
- `by_knob_level`: per knob and level, generated, dropped, disagreements, agreement, rejection rate, degraded agreement, median pixel margin and the `task_limited` flag (degraded agreement under 95% **or** median margin under the 0.75% gate).
- `pairs`: for each knob level, how many pairs with level 0 exist and how many are *usable* (both members kept).

### Gates

`gates_pass` requires overall agreement ≥ 99%, overall rejection ≤ 15% **and** the same two limits at every knob level. The CLI exits with code 1 (`DB-E101`) when it fails.

## Manifest and `repro`

`manifest["tasks_sha256"]` hashes the *content that matters* for the benchmark: for each task, the spec, the question (with its answer), the knob fields (`name`, `level`, `value`, `base`) and the verifier outcome (`status`, `reason`, `agree`, `answer`, `recovered`, `degraded_agree`). It does not hash PNG bytes.

`repro` reads `config.json`, regenerates the suite into a temporary directory (using the same generator, with the process pool), verifies it, and compares the fresh hash with the recorded one. Returning `(ok, recorded, fresh)`.

See [operations/reproducibility.md](../operations/reproducibility.md) for what this does and does not guarantee.

## Mock run

`run_model(out, "mock")` loops over verified tasks that were kept, asks `mock_reply(task)`, scores it with `normalize.score` and writes `results.jsonl`. It returns accuracy tables by question type, by number of categories and (for knob suites) by `knob:level`. Only the mock model is supported here; real models go through the [runner](model-runner.md).

Related: [data flow](../architecture/data-flow.md), [file formats](../api/file-formats.md).

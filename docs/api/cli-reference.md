# CLI reference

Entry points: `python -m dialbench ...` or, after `pip install -e .`, the `dialbench` script. Source: [`dialbench/cli.py`](../../dialbench/cli.py).

```text
python -m dialbench [OPTIONS] COMMAND [ARGS]...

Commands
  generate   Build the task set from seeds.
  verify     Re-derive every answer from the pixels and report agreement.
  run        Ask a model the questions and print an accuracy table.
  repro      Regenerate from seeds and compare the manifest.
  report     Paired McNemar + Holm analysis and a single-file offline HTML report.
```

All commands that work on a task set take `--out DIR` (default `dialbench_out`), the **run directory**. File layouts are in [file-formats.md](file-formats.md).

## Typical session

```mermaid
flowchart LR
    G["generate --suite knobs"] --> V["verify"]
    V --> RM["run --model mock"]
    V --> RG["run --model gemini"]
    RM --> RP["report"]
    RG --> RP
    V --> RE["repro"]
```

## `generate`

Build a task set from seeds.

| Option | Default | Meaning |
|---|---|---|
| `--suite` | `slice` | `slice` (Step 1 regression set), `knobs` (every difficulty knob, paired) or `deceptive` (honest vs truncated axes) |
| `--scale` | `smoke` | Slice suite only: `smoke` (50 tasks), `slice` (200) or `full` (1710) |
| `--bases` | `30` | Knob and deceptive suites: paired bases per knob |
| `--seed` | `0` | Base seed (`seed0`) |
| `--out` | `dialbench_out` | Run directory |

Task counts: the knob suite makes `bases x 22` tasks (5 + 5 + 5 + 5 + 2 levels across five knobs), so 5 bases give **110** and 30 bases give **660**; the deceptive suite makes `bases x 3` (15 and 90).

```bash
python -m dialbench generate --suite knobs --bases 5 --out demo_knobs
# generated 110 knobs tasks (5 paired bases per knob) in demo_knobs
```

## `verify`

Re-derive every answer from the pixels, write `verification.jsonl`, `rejections.jsonl` and `manifest.json`, and print agreement and per-level gates. Requires `tasks.jsonl`.

```text
generated 110  dropped 0  answered 110  disagreements 0
agreement 100.00% (target 99%)   intention-to-treat 100.00%   rejection 0.00% (cap 15%)
manifest sha256 1cba91391ceb0640
per knob level (gate = clean-twin or direct verification; degraded = verifier on the image the model sees):
  knob             lvl  gen drop  reject   agree  degraded  margin px  tag
  ...
pairs (each level vs its level-0 task on the same base):
  ...
```

Exit code `1` (`DB-E101`) if agreement is below 99%, rejection above 15%, or any knob level breaks either limit. `TASK-LIMITED` in the `tag` column marks a level the verifier cannot read well enough.

## `run`

Ask a model the questions of every *verified* task. Requires `verification.jsonl`.

| Option | Default | Meaning |
|---|---|---|
| `--model` | `mock` | `mock` (offline, deterministic, synthetic) or `gemini[:model-id]` (key and model from `.env`) |
| `--limit` | all | Only the first N verified tasks |
| `--budget` | `50.0` | Hard spend cap in USD (real models) |
| `--repeat` | `0` | Repeat index, part of the cache key |
| `--max-tokens` | `8192` | Output token limit; thinking tokens count |
| `--workers` | `1` | Concurrent real-model calls (the spend cap is still enforced) |
| `--yes` | off | Skip the spend confirmation |
| `--out` | `dialbench_out` | Run directory |

```bash
python -m dialbench run --model mock --out demo_knobs
python -m dialbench run --model gemini --out out_knobs --workers 5 --budget 8 --yes   # key in .env
```

Real runs print a worst-case cost estimate and ask for confirmation unless `--yes` is given; a non-interactive run without `--yes` is refused (`DB-E005`). The summary lists evaluated tasks, new calls, cache hits, failed calls, verdict counts, average tokens, new spend and the accuracy tables by question type, number of categories and knob level (for the deceptive knob it also counts wrong answers that match the misleading picture).

> The pre-run estimate assumes **200 tasks** when `--limit` is not given, so it under-reports a 750-task run. The spend cap itself is enforced from real token counts, not from this estimate. See [cost-and-limits](../operations/cost-and-limits.md).

## `repro`

Regenerate the suite from `config.json` into a temporary directory, verify it, and compare the resulting manifest hash with the recorded one.

```text
repro OK: manifest 190009d245f5c2a8 reproduced
```

Exit `1` (`DB-E102`) on a mismatch. Note that `repro` regenerates from `config.json` and compares against the *recorded* hash in `manifest.json`, so it detects a tampered manifest or a generator that no longer reproduces; it does not read the existing `tasks.jsonl`.

## `report`

```bash
python -m dialbench report demo_knobs demo_dec --out demo_report.html --open
```

| Argument / option | Default | Meaning |
|---|---|---|
| `DIRS...` | required | One or more run directories (knob and/or deceptive suites) |
| `--out` | `report.html` | Where to write the single-file offline report |
| `--open` | off | Open the report in the default browser |

Prints the number of real calls, the estimated spend and one headline per real model (the mock model is not summarized).

## Exit codes

| Code | Meaning | Raised by |
|---|---|---|
| `0` | Success | all |
| `1` | A quality gate failed, or the manifest did not reproduce | `verify` (`DB-E101`), `repro` (`DB-E102`) |
| `2` | Usage error: unknown suite, scale or provider, missing input file, no model, refused to spend without confirmation | `DB-E001` to `DB-E005` |
| `3` | Partial run: the spend cap was reached (rerun with a higher `--budget`; cached calls are not charged again) | `run` |
| `4` | Provider or authentication error (missing key, rejected key, unknown model, request rejected) | `run` |

## Error messages

Errors are printed to stderr in a fixed shape, with a concrete fix:

```text
DB-E002: demo_knobs\tasks.jsonl not found
  fix: generate and run a model first
```

| Code | Meaning |
|---|---|
| `DB-E001` | Unknown suite or scale |
| `DB-E002` | A required input file is missing in the run directory |
| `DB-E003` | Unsupported provider (only `gemini` and `mock` exist) |
| `DB-E004` | No Gemini model chosen (set `GEMINI_MODEL` or pass `gemini:<id>`) |
| `DB-E005` | Refusing to spend without confirmation in a non-interactive run (pass `--yes`) |
| `DB-E101` | Quality gate failed (see `rejections.jsonl`) |
| `DB-E102` | Manifest mismatch |
| `DB-E200` | Unexpected provider response |
| `DB-E201` | Authentication or configuration error: missing or rejected key, unknown model, rejected request |
| `DB-E203` | Transient failure after bounded retries (the call is scored `failed_call`, not as a model error) |

Troubleshooting steps for each: [operations/runbook.md](../operations/runbook.md).

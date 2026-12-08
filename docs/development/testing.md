# Testing

**135 tests** (`python -m pytest`): 96 engine and CLI tests, 29 web API tests and 10 PDF report tests. The recorded full run in [`validation/pytest_log.txt`](../../validation/pytest_log.txt) is the 124-test run that preceded the PDF report (124 passed); the 10 PDF report tests were added afterwards and passed when run on their own. The original 95-test engine suite took about 31 s inside Docker.

```bash
python -m pytest                              # everything
python -m pytest tests/test_verify.py -q -k fault   # only the fault-injection tests (2 tests)
python scripts/mutation_check.py              # break the verifier on purpose (about 10 minutes)
```

## Test map

| File | Tests | Covers |
|---|---|---|
| `test_spec_questions.py` | 6 | Seeded spec determinism and hash stability, per-field seeds, exact answers, the verifier view has no answer |
| `test_normalize.py` | 13 | Answer parsing and scoring: placeholders, ranges, `12K`, label matching |
| `test_verify.py` | 6 | Verifier accuracy, known-answer synthetic image, ambiguity gate, malformed images, **fault injection** |
| `test_verifier_gaps.py` | 3 | Gaps found by the mutation check: floating bars, ratio tolerance, strict vs tolerant reading |
| `test_pipeline.py` | 5 | Generate, verify gates, rejections never change the answer, mock run, repro and tamper detection |
| `test_knobs.py` | 24 | CIEDE2000 reference values, palette distances, pair invariants, clean twin, truncated axis, clutter |
| `test_knob_pipeline.py` | 7 | Per-level gate, task-limited tagging, usable pairs, twins only where needed, repro, nested mock curve |
| `test_deceptive.py` | 9 | Deceptive family: shared data and answer, ratio strength, axis-calibrated verification, fooled logic |
| `test_real_runner.py` | 17 | Gemini adapter with a mock transport, cache, spend cap, concurrency, key redaction, truncation, migration |
| `test_analyze.py` | 6 | McNemar and Holm against hand-computed values, "not testable" cells, offline report |
| `test_web_api.py` | 29 | Website API: deterministic generation, every difficulty dimension, signed tokens, tracing and streaming order, human-mode concealment, recorded-vs-live honesty, live Gemini gating with a stub (image and question only), verified-only model calls, real-math payload |
| `test_report_pdf.py` | 10 | PDF report: real PDF with the run's actual identifiers and numbers, embedded chart hash, secret redaction, partial benchmark label, verify-only, blocked-live and stub-live sections, gzip and malformed-input handling |

## Fault injection

The verifier must reject a broken chart. `render()` can shift the drawn ticks and/or the sidecar's tick rows (test-only arguments).

```mermaid
flowchart LR
    R["render(spec, fault_tick_shift_px=+/-3,<br/>fault_sidecar_shift_px=...)"] --> A["ticks and sidecar<br/>both shifted"]
    R --> B["sidecar alone<br/>shifted"]
    A --> V1["verifier: pixel-only baseline check"]
    B --> V2["verifier: tick cross-check"]
    V1 --> X["axis_mismatch (rejected)"]
    V2 --> X
```

| Fault | Test |
|---|---|
| Renderer and sidecar share a +3 or -3 px bug | `test_fault_both_renderer_and_sidecar_shifted_is_caught_by_the_pixel_only_check` |
| Sidecar alone shifted 4 px | `test_fault_sidecar_only_shift_is_caught` |
| Same faults on truncated and deceptive charts | `test_truncated_axis_is_read_correctly_and_faults_are_caught`, `test_tick_faults_on_a_deceptive_chart_are_caught` |
| Malformed or tiny images | `test_verifier_never_raises_on_malformed_images` |
| Tampered manifest hash | `test_repro_matches_and_detects_tampering` |
| 25 and 60 clutter lines | `test_unreadable_clutter_is_counted_against_readability_and_tags_the_level` |

## Mutation testing

`scripts/mutation_check.py` applies **12 deliberate breaks** to the verifier, scorer and ground-truth code, one at a time, in a scratch copy of the repository, and runs the relevant tests against each. A mutant that survives means the tests have a gap.

```mermaid
flowchart LR
    A["copy dialbench/ and tests/<br/>to a temp dir"] --> B["apply one mutation<br/>(exact string replace, must match once)"]
    B --> C["run pytest -x on the verifier, scoring,<br/>deceptive, knob, pipeline and gap tests"]
    C --> D{"tests fail?"}
    D -->|yes| K["killed (good)"]
    D -->|no| S["SURVIVED: a test gap"]
```

| # | Mutation | Killed by |
|---|---|---|
| 1 | tick positions no longer cross-checked against pixels | `test_fault_sidecar_only_shift_is_caught` |
| 2 | lowest tick no longer required to sit on the detected baseline | `test_fault_both_renderer_and_sidecar_shifted_is_caught_by_the_pixel_only_check` |
| 3 | bars no longer required to end on the baseline | `test_bars_floating_above_the_baseline_are_rejected` |
| 4 | ambiguity gate switched off | `test_ambiguity_gate_drops_near_ties` |
| 5 | calibration assumes the axis starts at zero | `test_verifier_recovers_the_data_ratio_through_the_axis_not_the_bar_heights` |
| 6 | ratio from bar heights instead of calibrated values | same test as 5 |
| 7 | numeric tolerance made infinite | `test_scoring_verdicts` |
| 8 | ratio agreement always true | `test_ratio_agreement_has_a_real_tolerance` |
| 9 | strict mode accepts bars crossed by clutter | `test_strict_mode_drops_a_bar_that_is_only_partly_covered` |
| 10 | scorer marks every label answer correct | `test_scoring_verdicts` |
| 11 | scorer marks every numeric answer correct | `test_scoring_verdicts` |
| 12 | ground truth for "highest" computed as "lowest" | `test_verify_metrics_and_gates` |

**Result: 12 of 12 killed** (`validation/mutation_results.json`; each mutant took 15 to 123 s). The first run killed **9 of 12**; mutants 3, 8 and 9 survived, which showed real gaps, and the three tests in `test_verifier_gaps.py` were written to close them. This is a hand-picked set of 12 mutants, not an exhaustive mutation score.

## What is not covered

- No continuous-integration workflow exists in the repository; tests run locally and in the Docker judge run.
- Rendering is tested through behavior (the verifier reading it back, invariants), not by pixel-exact image snapshots.
- The real Gemini API is never called by the tests (a mock `httpx` transport is used).

Related: [verification design](../architecture/verification-design.md), [VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md).

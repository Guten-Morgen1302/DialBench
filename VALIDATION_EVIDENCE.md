# Validation evidence

Everything below was produced by commands in this repository. Raw logs: `validation/pytest_log.txt` (full verbose test run),
`validation/mutation_results.json`, `examples/results/*` (manifests, verification and result logs for the 750 tasks).
Reproduce offline in Docker with `docker build -t dialbench . && docker run --rm dialbench`.

## 1. Tests

**135 tests** in the current suite (96 engine and CLI, 29 web API, 10 PDF report). The recorded log in `validation/pytest_log.txt` is the 124-test run (124 passed, 243 s) made before the PDF report tests were added; the 12 of 12 mutant result below was re-checked at that point.

| File | Covers |
|---|---|
| `test_spec_questions.py` | seeded spec, exact answers, spec hash stability |
| `test_normalize.py` | answer parsing and scoring (placeholders, ranges, `12K`, labels) |
| `test_verify.py` | verifier accuracy, ambiguity gate, malformed images, fault injection |
| `test_pipeline.py` | gates, manifest, repro, tampering |
| `test_knobs.py`, `test_knob_pipeline.py` | knob levels, pair invariants, CIEDE2000 reference values, clean-twin rule, per-level gate |
| `test_deceptive.py` | deceptive family: shared question and answer, misleading-ratio strength, axis-calibrated verification |
| `test_real_runner.py` | Gemini adapter (mock transport), cache, spend cap, concurrency, key redaction, truncation |
| `test_analyze.py` | exact McNemar and Holm against hand-computed values, "not testable" cells, offline report |
| `test_web_api.py` | website API: determinism, every dimension, tracing order, human-mode concealment, recorded vs live honesty, live gating with a stub |
| `test_report_pdf.py` | PDF report: real PDF with the run's actual numbers, redaction, partial label, verify-only and live sections |
| `test_verifier_gaps.py` | three gaps found by the mutation check (section 3) |

## 2. Verifier agreement and rejection

Gate: agreement at least 99%, rejection at most 15%, overall and per knob level. The verifier never sees the answer.

| Suite | Tasks | Agreement | Rejected | Manifest |
|---|---|---|---|---|
| Step 1 slice | 200 | 100% of 191 answered | 4.5% (9 dropped as ambiguous near-ties) | `6eb3940ee1eff4d1` |
| Knob suite | 660 | 100% | 0% | `14588f9a52955d30` |
| Deceptive suite | 90 | 100% | 0% | `75e0b4289e77b5f0` |

The 750 sweep tasks: 750 of 750 agree, 0 dropped, 0 disagreements. Every pair is usable: 30 of 30 pairs at every knob level
and both deceptive levels. All three manifests reproduce from seeds (`python -m dialbench repro`), and the knob and slice
manifests were reproduced from a fresh clone of the GitHub repository. Raw per-task outcomes: `examples/results/*_verification.jsonl`.

Degraded-image check (verifier reading the image the model actually sees, tolerant mode): 100% at every level of every knob.
Median top-two pixel margin: value gap 149.5 / 93.5 / 56 / 30 / 15 px across levels 0 to 4 (gate 4.5 px), so no level is
tagged task-limited. Deceptive tasks have no pixel margin because the answer is a ratio recovered through the axis ticks.

## 3. Fault injection and mutation testing

**Fault injection (the verifier must reject a broken chart):**

| Fault | Test | Result |
|---|---|---|
| Axis ticks and sidecar both shifted +3 or -3 px (renderer and sidecar share the bug) | `test_verify.py`, `test_knobs.py`, `test_deceptive.py` | caught by the pixel-only baseline check |
| Sidecar alone shifted 4 px | same files | caught |
| Malformed or tiny images | `test_verifier_never_raises_on_malformed_images` | no exception, rejected |
| Tampered manifest or task file | `test_repro_matches_and_detects_tampering` | `repro` reports a mismatch (exit code 1) |
| Heavy clutter (25 and 60 lines, far beyond the planned 6) | `test_unreadable_clutter_is_counted_against_readability_and_tags_the_level` | gate (clean twin) unaffected; degraded read counted as a failure; level tagged task-limited |
| Deceptive axis (verifier must not use bar heights) | `test_verifier_recovers_the_data_ratio_through_the_axis_not_the_bar_heights` | passes only with axis calibration |

**Mutation testing** (`python scripts/mutation_check.py`): 12 deliberate breaks of the verifier, scorer and ground-truth code,
each run against the tests in a scratch copy. Result: **12 of 12 killed** (`validation/mutation_results.json`).

The first run killed **9 of 12**. Three mutants survived, which showed real gaps in my tests:

| Surviving mutant | Gap | Fix |
|---|---|---|
| bars no longer required to end on the baseline | no test with floating bars | `test_bars_floating_above_the_baseline_are_rejected` |
| ratio agreement always true | no test of the ratio tolerance | `test_ratio_agreement_has_a_real_tolerance` |
| strict mode accepts bars crossed by clutter | strict versus tolerant bar reading untested | `test_strict_mode_drops_a_bar_that_is_only_partly_covered` |

After adding those three tests, all 12 are killed. This is a hand-picked set of 12 mutants, not an exhaustive mutation score.

## 4. Real-model sweep (gemini-3.8-flash)

750 calls, temperature 0, one call per task, 8,192 output tokens, 4 to 5 concurrent workers. 0 failed calls, 0 truncated
replies, 0 unparseable replies. Spend for this run: $2.54 (token counts at owner-supplied, unverified prices of $0.75 and
$3.75 per million input and output tokens). An earlier run of the same tasks at 4,096 output tokens cost about $2.49 more and
had 2 truncated replies, which is why the limit was raised. Cap: $50.

Accuracy and paired statistics (30 bases per cell; exact McNemar against level 0; Holm across the 4 testable cells (all clutter)):

| Knob | L0 | L1 | L2 | L3 | L4 | Significant drop? |
|---|---|---|---|---|---|---|
| number of bars | 29/30 | 29/30 | 30/30 | 30/30 | 30/30 | none; not testable at this n |
| gap between the top two | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 | none; not testable at this n |
| color similarity | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 | none; not testable at this n |
| clutter | 29/30 | 21/30 | **19/30** | 22/30 | 24/30 | **level 2 only: -33.3 points, Holm p = 0.0078** |
| axis mode (zero, truncated) | 29/30 | 30/30 | | | | none; not testable at this n |
| deceptive (honest, truncated, strongly truncated) | 30/30 | 30/30 | 30/30 | | | none; not testable at this n |

Clutter levels 1 and 3 have raw p = 0.0215 and 0.0391 but Holm-adjusted p = 0.0645 and 0.0781, so they are not
significant after correction. Level 4 is not significant either (raw p = 0.125), and the curve is not monotone, so clutter is a
real weakness but not a clean ramp. "Not testable at this n" means fewer than 6 discordant pairs, so a significant result was
impossible; it does not mean the model is unaffected. The clutter drop appeared in both the 4,096-token and 8,192-token runs.

## 5. Failure cases

- **Model errors:** 38 of 750 answers wrong, all on the knob suite. 35 are on clutter levels 1 to 4 (9, 11, 8, 6); the other 3 are
  single misses at level 0 of axis mode, clutter and number of bars, and at level 1 of number of bars. The deceptive suite had 0 wrong answers, so the model was not
  fooled by truncated axes on ratio questions.
- **Verifier rejections:** the Step 1 slice dropped 9 of 200 tasks as ambiguous near-ties (0.75% of image height gate). No task
  in the 750 sweep tasks was dropped.
- **Known limits:** bar charts only; the verifier uses renderer position hints (guarded by the pixel-only cross-check); 30 bases
  per knob cannot detect small effects; one call per task, no repeat variance. See `TECHNICAL_EXPLANATION.md`.

## 6. Documented fixes found during development

There were no manual edits to generated outputs: every task, image and report is produced by the pipeline from seeds.
Defects found in my own code and fixed:

1. **Tick-shift fault missed in one direction.** The baseline check let a downward shift through. Fixed: the lowest tick must sit
   on the bottom spine detected in the pixels and bars must end on it; both directions are now tested.
2. **Palette drift.** Color levels missed their target CIEDE2000 distance because of sRGB clipping. Rebuilt the generator greedily
   on the realized distance; level 40 still realizes 28.7 to 40 and is documented.
3. **False claim about heavy clutter.** I had claimed the verifier "fails closed". A test showed it can read about 1 unit off at
   25 lines. Rewrote the claim and test: wrong or missing degraded reads count against readability and tag the level.
4. **Truncated model replies.** Thinking tokens count as output and cut replies off at 2,048 and then 4,096 tokens. Added a
   `truncated` verdict, recorded the finish reason, and raised the limit to 8,192.
5. **Deceptive levels collapsing.** My first truncation fractions (0.5 and 0.9) rounded down to the same axis start on some bases.
   Retuned to 0.75 and 0.92 and made generation retry until the levels differ and the mild level already overstates the ratio.
6. **Spend-cap overshoot under concurrency.** A test showed four parallel calls could pass the cap before any cost was known. The
   first call now runs alone to learn the real cost, and every in-flight call holds a reservation.
7. **Wrong pair count in an earlier report.** I wrote "120 pairs per knob level"; the correct figure is 30 per level.
8. **Three verifier test gaps** found by mutation testing (section 3).

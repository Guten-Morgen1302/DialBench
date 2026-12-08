# Documentation audit

Audit date: **2026-11-30**. Scope: the root [`README.md`](../README.md) and everything under `docs/`.
Method: every claim was checked against the source code, the tests, the committed evidence (`VALIDATION_EVIDENCE.md`, `validation/`, `examples/`), or by running the code. Where something could not be checked, it is listed under **Open items**.

## 1. What was checked and how

| Check | Result |
|---|---|
| Read all 16 modules in `dialbench/` and the two scripts before writing | Done; docs describe the code as read |
| Every `DB-Exxx` error code in the source is in the [CLI reference](api/cli-reference.md) | 10 of 10 |
| Every module is referenced in the docs | 16 of 16 |
| Every CLI command is documented with its options and defaults | 5 of 5 |
| Relative links, image paths and heading anchors in all Markdown files | See table below |
| Every Mermaid diagram renders with Mermaid 11.4.0 in headless Chrome | See table below |
| The Python example in [python-api.md](api/python-api.md) runs as written | Yes: `ok Berry truth: Berry agree: True`, then `44 1.0 True`, `44 True` |
| Test count | 95 by `pytest --collect-only` (per-file counts in [testing.md](development/testing.md) sum to 95) and `95 passed in 31.32s` in the Docker run |
| Manifest hashes `6eb3940ee1eff4d1`, `14588f9a52955d30`, `75e0b4289e77b5f0` | Reproduced inside the Docker run on 2026-11-30 |
| Mutation results | `validation/mutation_results.json`: 12 killed of 12 (per-mutant table in [testing.md](development/testing.md) copied from it) |
| Committed report is offline | `examples/report.html`: 0 `<script>`, 0 `http(s)` references, 0 external `src`/`href` |
| Committed report can be rebuilt from seeds + committed logs | All text, numbers and tables identical (23,246 characters outside images); the 2 embedded PNGs differ in about 0.6% of pixels ([details](frontend/report.md#rebuilding-the-committed-report)) |
| Docker timings (build 1 min 49 s, run 1 min 44 s) | Measured once on one machine; stated as such |
| Worked statistics example (clutter, Holm p = 0.0078) | Recomputed by hand from the exact test and Holm definitions in [statistics.md](architecture/statistics.md); matches the report's table |

### Mechanical results (`video/check_docs.py`, run after the last edit)

| Measure | Value |
|---|---|
| Markdown files scanned | 51 (including the project's pre-existing documents; `CLAUDE.md` excluded) |
| Links and images checked | 295 |
| Broken links, images or anchors | **0** |
| Mermaid diagrams | 39 |
| Diagrams that failed to render | **0** |

## 2. Key claims and their evidence

| Claim in the docs | Evidence |
|---|---|
| 750 sweep tasks (660 knob + 90 deceptive), 750/750 verifier agreement, 0 dropped | `VALIDATION_EVIDENCE.md` section 2; `examples/results/*_manifest.json` |
| Clutter level 2: -33.3 points, Holm p = 0.0078; other cells "not testable at this n" | `examples/report.html` paired-tests table; `VALIDATION_EVIDENCE.md` section 4 |
| 0 wrong answers on the deceptive suite; 38 of 750 wrong overall, all on the knob suite | `VALIDATION_EVIDENCE.md` section 5 |
| Real sweep: 750 calls, $2.54 at owner-supplied prices | `VALIDATION_EVIDENCE.md` section 4 |
| Verifier thresholds (99%, 15%, 95%, 0.75%, 1.5 px, tolerances) | `pipeline.py`, `verify.py` constants |
| Seed formula `seed0 + 1000 x (knob index + 1) + b` | `pipeline.generate_knobs`; consistent with example `clutter_base4000` |
| `repro` compares against the recorded hash and does not read `tasks.jsonl` | `pipeline.repro`; `tests/test_pipeline.py::test_repro_matches_and_detects_tampering` |

## 3. Inconsistencies found in the project itself

These were found while documenting. They are **reported, not fixed**: no source file or existing evidence document was modified during this documentation pass (only `README.md` was rewritten, and the previous version is preserved in `video/work/backup/README.original.md`).

| # | Where | Finding | Suggested fix |
|---|---|---|---|
| 1 | `dialbench/knobs.py` line 28 | A comment says gridlines turn on "from level 2", but the code is `gridlines=level >= 1` (from level 1) | Fix the comment (the docs follow the code) |
| 2 | `dialbench/cli.py` line 117 | The pre-run cost estimate assumes 200 tasks when `--limit` is omitted, so it under-reports a 750-task run. The spend *cap* is unaffected | Use the number of verified tasks |
| 3 | `VALIDATION_EVIDENCE.md` section 3 | Lists "Tampered manifest or task file" as caught by `repro`. The test tampers only with the manifest hash; `repro` never reads `tasks.jsonl` | Reword to "tampered manifest hash" |
| 4 | `dialbench/pipeline.py` line 245 | Error text "only the mock model exists in Step 1" is stale (real models run through `runner.py`) | Reword |
| 5 | `dialbench/cli.py` line 1 | Module docstring lists `generate | verify | run | repro` and omits `report` | Add `report` |
| 6 | Repository root | `pyproject.toml` declares MIT, but there is no `LICENSE` file | Add a `LICENSE` file |
| 7 | `pyproject.toml` | Dependencies are unpinned and there is no lockfile; a future library release could change rendering | Pin the versions that produced the manifests |
| 8 | Environment, not code | In an Anaconda base environment with Typer 0.9.0 next to a newer Click, `python -m dialbench --help` crashes | Pin `typer` and `click`, or use a clean virtual environment (documented in [setup](development/setup.md)) |
| 9 | Demo narration and video description | The narration says "interactive HTML report"; the report has no scripts, only hover tooltips ([ADR-0007](decisions/0007-offline-single-file-report.md)). Acceptable, but "interactive" is generous | Say "self-contained HTML report" if precision matters |

## 4. Open items (not verifiable from here)

| Item | Status |
|---|---|
| YouTube video link `https://youtu.be/4M5qS-X4YeE` | Supplied by the team; **not opened or verified** during this audit |
| Evaluated model id `gemini-3.8-flash` and the price table | Recorded in the repository's own evidence; **not independently verified** |
| Team member names and roles | Added to the README Team table; the three non-lead roles were assigned by the project lead's assistant and should be confirmed by each member |
| Slide deck | Added as a PDF: [`docs/presentation/`](presentation/README.md). Its first slide still says "95 tests" (exported before later tests were added) |
| Docker timings on other machines | Single observation only |
| WCAG conformance of the HTML report | Basic practices only; **not audited** |
| Security | Controls described from the code and tests; **no security audit** was performed |

## 5. How to keep the docs honest

1. When a number in a table moves (task counts, hashes, p-values), update it in the README, [`VALIDATION_EVIDENCE.md`](../VALIDATION_EVIDENCE.md) and the affected `docs/` pages; the claims table above shows where each comes from.
2. Re-run the link and diagram check after any edit to `docs/`.
3. If `verify.py`, `pipeline.py` constants or the knob levels change, re-read [verification design](architecture/verification-design.md) and [difficulty knobs](architecture/difficulty-knobs.md) against the code.
4. Keep "Known limits" in the README and in [ADR-0011](decisions/0011-bar-charts-only-scope.md) in sync with `TECHNICAL_EXPLANATION.md`.

# ADR-0006: Seeded reproducibility and a manifest hash

**Status:** Accepted

## Context

A benchmark is only useful if others can regenerate exactly the same tasks, and if adding a feature later does not silently change old results.

## Decision

- **Every spec field draws from its own derived seed** (`derive_seed(base, field)` = SHA-256 of `"{base}:{field}"`), so adding a field never reshuffles the others.
- Knob suites derive base seeds from `seed0`, the knob index and the base number, so any suite is a pure function of `(suite, seed0, bases)`.
- Process-pool generation returns rows in job order, so scheduling cannot change the output.
- `verify` writes a **manifest hash**: SHA-256 over one canonical record per task (spec, question, knob fields and verifier outcome). `repro` regenerates the suite into a temporary directory and compares the hash.

## Consequences

- Any of the three suites can be recreated from `config.json` alone, and was reproduced from a fresh clone of the repository for the knob and slice manifests.
- The hash covers **content and verified outcome, not PNG bytes**. A rendering change that leaves every spec, question and verifier outcome unchanged would not change the hash; conversely a different matplotlib version that changes a verifier outcome would. The Docker image pins `python:3.12-slim` with dependencies installed at build time.
- `repro` compares against the recorded hash in `manifest.json`; it does not inspect the existing `tasks.jsonl`.

## Evidence

- `dialbench/spec.py` (`derive_seed`), `dialbench/pipeline.py` (`generate_knobs`, `verify_all`, `repro`).
- `tests/test_spec_questions.py`: `test_spec_is_deterministic_and_hash_stable`, `test_derived_seeds_are_independent_per_field`; `tests/test_pipeline.py`: `test_repro_matches_and_detects_tampering`; `tests/test_knob_pipeline.py`: `test_knob_suite_repro_and_mock_curve_is_nested_per_base`.
- Manifests `6eb3940ee1eff4d1` (slice), `14588f9a52955d30` (knobs), `75e0b4289e77b5f0` (deceptive) reproduce, including inside the Docker run.

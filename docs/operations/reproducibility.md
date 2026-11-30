# Reproducibility

"Reproducible" has a precise meaning here: **anyone can regenerate the same tasks, with the same answers, and obtain the same verified outcomes**, and can check that with one command.

## What is reproducible

| Artifact | Reproducible? | How |
|---|---|---|
| Task specs, questions, exact answers | Yes | Pure functions of `(suite, seed0, bases)`; per-field derived seeds |
| Task ids | Yes | Hash of the canonical spec, question and knob metadata |
| Verifier outcomes (status, answer, recovered values, degraded agreement) | Yes, for the same library versions | Deterministic renderer and verifier |
| `tasks_sha256` in the manifest | Yes | `repro` |
| Statistics and the report, given the same result logs | Yes | Deterministic analysis; report content depends only on the logs |
| PNG bytes | Not guaranteed across library versions | Not hashed; see below |
| Real model replies | Not guaranteed | Temperature 0 does not guarantee identical replies. The cache makes **your own reruns** identical and free; the committed logs in `examples/results/` are the record of the sweep |

## The three suites

| Suite | `config.json` | Manifest (`tasks_sha256`, first 16) | Tasks |
|---|---|---|---|
| Step 1 slice | `suite slice, seed0 0, count 200` | `6eb3940ee1eff4d1` | 200 (191 answered; 9 dropped as near-ties) |
| Knobs | `suite knobs, seed0 0, bases 30` | `14588f9a52955d30` | 660 |
| Deceptive | `suite deceptive, seed0 0, bases 30` | `75e0b4289e77b5f0` | 90 |

These hashes were reproduced during the project (including from a fresh clone) and again **inside the Docker run** on 2026-11-30, in a different environment from the one that recorded them.

## How to check

```bash
python -m dialbench generate --suite knobs --out out_knobs
python -m dialbench verify --out out_knobs      # prints: manifest sha256 14588f9a52955d30
python -m dialbench repro --out out_knobs       # repro OK: manifest 14588f9a52955d30 reproduced
```

```mermaid
sequenceDiagram
    participant U as You
    participant R as repro
    participant T as temp directory
    U->>R: repro --out out_knobs
    R->>R: read config.json and the recorded tasks_sha256
    R->>T: regenerate the suite from seed0, bases, suite
    R->>T: verify_all
    T-->>R: fresh tasks_sha256
    R-->>U: repro OK, or DB-E102 with both hashes
```

## What the manifest hash covers (and does not)

Covered: for each task, the spec, the question and answer, the knob fields (`name`, `level`, `value`, `base`) and the verifier outcome. **Not covered:** PNG bytes and any timing.

Consequences:

- A change that alters a spec, an answer or a verifier outcome changes the hash (good: the benchmark changed).
- A change to pixel bytes that leaves every outcome intact would **not** change the hash.
- `repro` regenerates and compares against the **recorded** hash; it does not read the existing `tasks.jsonl`. It detects a tampered manifest hash or a generator that no longer reproduces, not an edited task file.

## Environment sensitivity

`pyproject.toml` lists `httpx`, `matplotlib`, `numpy`, `pillow` and `typer` **without version pins**, and there is no lockfile. The Docker image installs the latest compatible versions at build time. The documented hashes reproduced in two different environments (the development machine and the Docker image), which is good evidence of stability, but it is not a guarantee against a future matplotlib or NumPy release that changes rendering enough to alter a verifier outcome. If that ever happens, `repro` reports `DB-E102`; pin the versions that recorded the manifest and compare.

## Rebuilding the committed report

The committed `examples/results/` logs plus the seeds are enough to rebuild the report's inputs: regenerate and verify both suites, place the committed `*_results_gemini.jsonl` files into the run directories as `results_gemini.jsonl`, run the mock model, and call `report`. The exact steps and the outcome of doing this are in [frontend/report.md](../frontend/report.md#rebuilding-the-committed-report).

Related: [ADR-0006](../decisions/0006-seeded-reproducibility-manifest.md), [database / manifest hash](../database/README.md#the-manifest-hash).

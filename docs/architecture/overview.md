# Architecture overview

## Purpose

DialBench answers one question: **at what difficulty does a vision model stop reading a chart correctly, and does a misleading axis fool it?** It does this by building tasks whose answers are *trustworthy* (verified from pixels) and whose difficulty is a *controlled dial* (one knob at a time, paired on the same chart).

## System context

```mermaid
flowchart LR
    user(["Researcher or judge"])
    subgraph DB["DialBench (one Python package, one process tree)"]
        cli["CLI"]
        factory["Task factory<br/>spec, knobs, renderer"]
        verifier["Pixel verifier"]
        runner["Model runner"]
        analysis["Analysis and report"]
    end
    gemini[("Gemini REST API<br/>generativelanguage.googleapis.com")]
    disk[("Output directory<br/>JSONL, PNG, manifest, report.html")]
    sqlite[("cache.sqlite")]
    user --> cli
    cli --> factory --> verifier
    cli --> runner
    cli --> analysis
    runner -->|HTTPS, key in header| gemini
    runner <--> sqlite
    factory --> disk
    verifier --> disk
    runner --> disk
    analysis --> disk
    disk -.->|open report.html offline| user
```

The only external dependency at run time is the Gemini API, and only for real-model runs. The default path (generate, verify, mock run, report, Docker judge run) needs **no network and no API key**.

## Modules and dependencies

```mermaid
flowchart LR
    cli --> pipeline
    cli --> runner
    cli --> report
    cli --> env
    pipeline --> knobs
    pipeline --> spec
    pipeline --> questions
    pipeline --> render
    pipeline --> verify
    pipeline --> mock
    pipeline --> normalize
    knobs --> color
    knobs --> render
    knobs --> questions
    knobs --> spec
    render --> spec
    questions --> spec
    mock --> spec
    normalize --> verify
    runner --> pipeline
    runner --> cache
    runner --> providers
    runner --> normalize
    runner --> verify
    providers --> env
    report --> analyze
    report --> knobs
    report --> providers
```

| Layer | Modules | Responsibility |
|---|---|---|
| Interface | `cli.py`, `__main__.py` | Typer commands, exit codes, error messages |
| Truth | `spec.py`, `questions.py` | Seeded scene description, questions and exact answers |
| Difficulty | `knobs.py`, `color.py` | Five knobs and the deceptive family; CIEDE2000 palette generator |
| Rendering | `render.py` | Deterministic PNG plus a *sidecar* (axis ticks, bar boxes) |
| Verification | `verify.py` | Independent re-derivation of the answer from pixels |
| Orchestration | `pipeline.py` | generate, verify, quality gates, manifest hash, repro, mock run |
| Model evaluation | `runner.py`, `providers.py`, `cache.py`, `normalize.py`, `mock.py`, `env.py` | Cached, spend-capped model calls; reply parsing and scoring; secrets handling |
| Analysis | `analyze.py`, `report.py` | Paired McNemar + Holm; single-file HTML report |

## Runtime topology

- **One Python process tree, no services.** There is no server, database server or queue.
- **Generation** uses a `ProcessPoolExecutor` (up to 8 workers) because rendering is CPU-bound. Results are returned in job order, so output is deterministic regardless of scheduling.
- **Real-model calls** use a `ThreadPoolExecutor` (`--workers`, default 1) because they are network-bound. Cache access and spend accounting stay on the main thread.
- **State** lives in plain files in one output directory plus a SQLite file for the answer cache. See [data-flow.md](data-flow.md) and [../database/README.md](../database/README.md).

## Design principles

1. **Truth before pixels.** Answers come from the seeded spec, not from the image ([ADR-0001](../decisions/0001-truth-before-pixels.md)).
2. **A verifier that can fail.** Fault-injection tests and mutation testing prove the checks have teeth ([ADR-0002](../decisions/0002-independent-pixel-verifier.md)).
3. **One dial at a time, paired.** Levels share data and question; only the knob changes ([ADR-0004](../decisions/0004-paired-single-knob-design.md)).
4. **Say "not testable", not "no effect".** ([ADR-0005](../decisions/0005-exact-mcnemar-holm.md)).
5. **Reproducible by construction.** Per-field derived seeds and a manifest hash ([ADR-0006](../decisions/0006-seeded-reproducibility-manifest.md)).
6. **Never overspend, never leak a key.** Reservation-based spend cap, header auth, scrubbed errors ([ADR-0008](../decisions/0008-sqlite-cache-and-spend-reservation.md), [security](../operations/security.md)).

## Quality attributes

| Attribute | How it is achieved | Evidence |
|---|---|---|
| Correctness of ground truth | Truth from spec; independent pixel verifier; 99% agreement and 15% rejection gates, overall and per knob level | 750/750 sweep tasks agree ([VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md)) |
| Reproducibility | Deterministic renderer, per-field seeds, manifest hash, `repro` command | All three manifests reproduce |
| Statistical honesty | Exact McNemar on paired data, Holm correction, "not testable at this n" | [statistics.md](statistics.md) |
| Cost safety | Cache, reserved spend before dispatch, hard cap with exit code 3 | [cost-and-limits](../operations/cost-and-limits.md) |
| Offline operation | Mock model, single-file report with no scripts or network | [Docker judge run](../deployment/judge-run.md) |
| Testability | 135 tests, fault injection, 12 mutants | [testing](../development/testing.md) |

## Technology

| Concern | Choice |
|---|---|
| Language | Python 3.11+ |
| Rendering | matplotlib (Agg backend), NumPy, Pillow |
| CLI | Typer |
| HTTP | httpx (plain REST, no vendor SDK) |
| Cache | SQLite (WAL) |
| Tests | pytest |
| Packaging | `pyproject.toml` (setuptools), Dockerfile on `python:3.12-slim` |

## Scope and non-goals

In scope: bar charts; four question types (highest bar, read a value, compare two bars, ratio); five difficulty knobs; a deceptive family; mock and Gemini models.
Not built (see [ADR-0011](../decisions/0011-bar-charts-only-scope.md)): line and pie charts, log and dual axes, a resolution knob, other providers, a hosted web demo.

# Backend

DialBench has no server. "Backend" here means the Python package in [`dialbench/`](../../dialbench) (about 2,000 lines), which does all the work behind the CLI.

## Module map

| Module | Lines | Responsibility | Deep dive |
|---|---|---|---|
| `spec.py` | 78 | `SceneSpec`, per-field seed derivation, slice-suite scenes | [generation](generation.md) |
| `questions.py` | 61 | Questions and exact answers from the spec; the verifier's answer-free view | [generation](generation.md) |
| `knobs.py` | 155 | The five knobs and the deceptive family; pair invariants | [difficulty knobs](../architecture/difficulty-knobs.md) |
| `color.py` | 117 | sRGB to Lab, CIEDE2000, constant-distance palette generator | [generation](generation.md) |
| `render.py` | 127 | Deterministic bar-chart renderer, sidecar, clean twin, fault arguments | [generation](generation.md) |
| `verify.py` | 143 | Pixel verifier with axis cross-check | [verification design](../architecture/verification-design.md) |
| `pipeline.py` | 287 | `generate`, `generate_knobs`, `verify_all`, gates, manifest, `run_model` (mock), `repro` | [pipeline](pipeline.md) |
| `providers.py` | 130 | Gemini REST adapter, error classes, price table | [provider adapter](../api/provider-adapter.md) |
| `cache.py` | 58 | SQLite answer cache and spend ledger | [database](../database/README.md) |
| `runner.py` | 130 | Real-model run: cache, reservations, bounded concurrency, verdicts | [model runner](model-runner.md) |
| `normalize.py` | 58 | Parse `ANSWER:` lines and score replies | [model runner](model-runner.md) |
| `mock.py` | 46 | Deterministic offline reference model | [model runner](model-runner.md) |
| `analyze.py` | 122 | Exact McNemar, Holm, per-cell analysis, headline | [statistics](../architecture/statistics.md) |
| `report.py` | 229 | Single-file offline HTML report | [frontend / report](../frontend/report.md) |
| `cli.py` | 205 | Typer commands, exit codes, error shape | [CLI reference](../api/cli-reference.md) |
| `env.py` | 42 | `.env` loader and secret scrubbing | [security](../operations/security.md) |

## Responsibilities by stage

```mermaid
flowchart LR
    subgraph T["Truth and tasks"]
        spec --> questions --> knobs
        color --> knobs
    end
    subgraph R["Render and check"]
        render --> verify
    end
    subgraph O["Orchestrate"]
        pipeline
    end
    subgraph M["Models"]
        providers --- runner
        cache --- runner
        normalize --- runner
        mock
    end
    subgraph A["Analyze and present"]
        analyze --> report
    end
    T --> R --> O --> M --> A
```

## Conventions you will see everywhere

- **Module docstring first**, `from __future__ import annotations`, standard-library imports before third-party before local.
- **Determinism**: anything random draws from `random.Random(derive_seed(seed, "<field>"))`, never the global generator.
- **Errors**: the CLI raises `typer.Exit` with a stable `DB-Exxx` code and a "fix" line; the provider layer raises typed exceptions (`AuthConfigError`, `TransientError`, `ProviderError`).
- **No hidden state**: every stage reads and writes files in the run directory; there are no globals, daemons or caches beyond `cache.sqlite`.

Related: [architecture overview](../architecture/overview.md), [Python API](../api/python-api.md).

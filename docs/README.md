# DialBench documentation

DialBench is a **Visual Task Factory with a difficulty dial**: it generates synthetic bar charts from known numbers, re-derives every answer from the pixels with an independent verifier, and measures where vision models stop reading charts correctly. This folder explains how it is built, how to run it, and why each design choice was made.

> New here? Read the [project README](../README.md) first (2 minutes), then pick a path below.

## Reading paths

```mermaid
flowchart LR
    A([You are here]) --> J{Who are you?}
    J -->|Judge, 10 min| P1["README<br/>Architecture overview<br/>Difficulty knobs<br/>Verification design"]
    J -->|Engineer, 30 min| P2["Setup<br/>Backend README<br/>File formats<br/>Testing"]
    J -->|Researcher| P3["Statistics<br/>Decisions (ADRs)<br/>Reproducibility<br/>Known limits"]
    J -->|Operator| P4["Docker<br/>Runbook<br/>Cost and limits<br/>Security"]
```

## Sections

| Section | Start with | Contents |
|---|---|---|
| [Architecture](architecture/README.md) | [Overview](architecture/overview.md) | Context, modules, data flow, difficulty knobs, verification design, statistics |
| [API](api/README.md) | [CLI reference](api/cli-reference.md) | CLI, Python API, file formats, provider adapter contract |
| [Backend](backend/README.md) | [Module map](backend/README.md) | Generation, pipeline and gates, model runner, scoring |
| [Database](database/README.md) | [Storage model](database/README.md) | Output directory, SQLite cache, manifest hash |
| [Decisions](decisions/README.md) | [Index](decisions/README.md) | 11 architecture decision records |
| [Deployment](deployment/README.md) | [Docker](deployment/docker.md) | Judge image, judge run |
| [Development](development/README.md) | [Setup](development/setup.md) | Setup, testing and mutation testing, contributing |
| [Frontend](frontend/README.md) | [The HTML report](frontend/report.md) | Offline report, CLI output design |
| [Web app](../WEB_DEPLOYMENT.md) | | Live Vercel console, streaming trace, live Gemini, PDF report, deploy and rollback |
| [Operations](operations/README.md) | [Runbook](operations/runbook.md) | Runbook, cost and limits, reproducibility, security |
| [Presentation](presentation/README.md) | | The submitted slide deck (PDF) |
| [Documentation audit](DOCUMENTATION_AUDIT.md) | | What was verified against the code and what is still open |

## Conventions used in these docs

- **Diagrams are Mermaid** and render on GitHub. Image assets live in [`assets/`](assets).
- **Numbers come from the repository's own evidence** (`VALIDATION_EVIDENCE.md`, `examples/`, `validation/`) or from reading the code. Where something could not be verified, the doc says so.
- **Paths** are relative to the repository root unless stated.
- **"Task"** = one chart image + one question + one exact answer. **"Base"** = one seeded chart that all levels of a knob are derived from. **"Level"** = one step of a difficulty knob (level 0 is the easiest reference).

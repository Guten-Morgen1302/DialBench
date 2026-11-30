# ADR-0010: A Docker judge image that runs everything offline with the mock model

**Status:** Accepted

## Context

Judges should be able to verify our claims in one command, on any machine, without an API key, without spending money and without network access at run time.

## Decision

Ship a Dockerfile (`python:3.12-slim`) that installs dependencies **at build time** and whose default command runs [`scripts/judge_run.sh`](../../scripts/judge_run.sh): the full test suite, then generate, verify and `repro` for the slice, knob and deceptive suites, the **mock model**, and the offline report. The script stops on the first failure (`set -eu`). The real Gemini sweep is **not** re-run; its logs and report are committed under `examples/`.

## Consequences

- One command (`docker build` then `docker run`) reproduces the manifests, the gates and the report with no secrets: `.dockerignore` excludes `.env`.
- The mock curve is synthetic, so the container proves the *pipeline* (verification, reproducibility, tests, report), not the model results. The committed real-sweep evidence covers those.
- Observed once on one Windows machine with Docker Desktop: build 1 min 49 s, run 1 min 44 s (95 tests passed in 31 s), ending with `done: /tmp/dialbench_judge/report.html`. Timings depend on hardware and network speed.
- The build needs network (pip); only the run is offline.

## Evidence

- `Dockerfile`, `.dockerignore`, `scripts/judge_run.sh`.
- [Docker](../deployment/docker.md) and [judge run](../deployment/judge-run.md).

# Docker

The image is built for **judges and reviewers**: one build, one run, everything verified offline.

```bash
docker build -t dialbench .
docker run --rm dialbench
```

## What is in the image

```mermaid
flowchart TB
    base["python:3.12-slim"] --> env["ENV PYTHONDONTWRITEBYTECODE=1<br/>PYTHONUNBUFFERED=1<br/>MPLCONFIGDIR=/tmp/mpl"]
    env --> wd["WORKDIR /app"]
    wd --> meta["COPY pyproject.toml README.md"]
    meta --> pkg["COPY dialbench/"]
    pkg --> pip["RUN pip install -e '.[dev]'<br/>(needs network at BUILD time)"]
    pip --> tests["COPY tests/"]
    tests --> scripts["COPY scripts/"]
    scripts --> ex["COPY examples/"]
    ex --> cmd["CMD sh scripts/judge_run.sh"]
```

| Line | Why |
|---|---|
| `FROM python:3.12-slim` | Small Python image; DialBench requires Python 3.11 or newer |
| `ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1` | No `.pyc` files; unbuffered logs so output streams live |
| `ENV MPLCONFIGDIR=/tmp/mpl` | matplotlib needs a writable config and cache directory in a read-only-ish container |
| `COPY pyproject.toml README.md` then `dialbench/` then `pip install` | Copying the package metadata and source **before** tests and examples means dependency installation is cached across edits to tests, scripts and examples |
| `pip install -e ".[dev]"` | Installs the package and `pytest` at build time, so **the run needs no network** |
| `COPY tests scripts examples` | The tests and the judge script run inside the container; `examples/` supplies the committed sample data |
| `CMD ["sh", "scripts/judge_run.sh"]` | The default command is the full offline check |

`.dockerignore` excludes `.git`, `.env`, `.env.*`, `out_*`, `dialbench_out`, logs, caches and `*.egg-info`, so **a local `.env` can never be copied into the image**. The `docs/` and `validation/` folders are not copied (the container does not need them).

## Reading the report from the container

The script writes `/tmp/dialbench_judge/report.html`. To get it onto your machine, mount a folder and set `OUT`:

```bash
docker run --rm -v "$PWD/out:/out" -e OUT=/out dialbench
# open out/report.html
```

On Windows with Git Bash, prefix the command with `MSYS_NO_PATHCONV=1` so the path is not rewritten.

## Observed run

On one Windows 11 machine with Docker Desktop (a single observation, not a benchmark):

| Step | Time | Result |
|---|---|---|
| `docker build -t dialbench .` | 1 min 49 s | built, tagged `dialbench:latest` |
| `docker run --rm dialbench` | 1 min 44 s | 95 tests passed (31 s; observed on the original 95-test suite, which now has 135 tests); all repro checks OK; ended with `done: /tmp/dialbench_judge/report.html` |

Build time depends on network speed; run time depends on CPU count (generation uses a process pool).

## What the container does not do

- It does **not** call any model API. The real Gemini sweep needs a key and network, and its committed results are in `examples/`.
- It does not publish anything. No ports are exposed.

## Real model runs

The image contains no key and is not meant for real sweeps. The supported real-model path is a local install ([setup](../development/setup.md)); mind the [cost controls](../operations/cost-and-limits.md).

Related: [judge run](judge-run.md), [ADR-0010](../decisions/0010-docker-judge-image-mock-model.md).

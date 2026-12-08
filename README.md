<p align="center">
  <img src="docs/assets/banner.png" alt="DialBench: where does a vision model stop reading charts?" width="100%">
</p>

<h3 align="center">A difficulty dial for chart reading, where every answer is re-derived from the pixels.</h3>

<p align="center">
  Team <b>ConsoleLog</b> &nbsp;·&nbsp; Innodata AI Hackathon &nbsp;·&nbsp; Challenge 02 &nbsp;·&nbsp; Track 2 (Visual Problem &amp; Model Evaluation)
</p>

<p align="center">
  <img alt="tests" src="https://img.shields.io/badge/tests-135%20passed-brightgreen">
  <img alt="verifier agreement" src="https://img.shields.io/badge/verifier%20agreement-100%25-brightgreen">
  <img alt="mutants killed" src="https://img.shields.io/badge/mutants%20killed-12%2F12-brightgreen">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-blue">
  <img alt="runs offline" src="https://img.shields.io/badge/judge%20run-offline%20in%20Docker-informational">
</p>

---

## Live prototype

**https://dialbench.vercel.app** is the working website: a single execution console that runs the real Python engine on Vercel, streams the execution trace as it happens, overlays the verifier's pixel measurements on the generated chart, and shows the runtime mathematics. Live Gemini evaluation runs on the project's server-side key (see [WEB_DEPLOYMENT.md](WEB_DEPLOYMENT.md)); recorded Gemini responses are always labelled RECORDED. The Summary panel exports a research-style **PDF report** of any run.

**How to test it (judges):** open the site, press *Run*, pick a mode and press *Execute Pipeline*. No account, key or install is needed. *Live Gemini* makes a real model call, *Recorded* replays the stored 750-task benchmark, *Verify only* runs just the engine and pixel verifier, *Human* lets you answer first. *Full Benchmark* runs 10 to 100 tasks. Docker below is optional: it reproduces the offline judge run (tests, reproducibility check, offline report) with no network and a mock model.

**Docker (judges, no network needed at run time):**

```bash
docker pull ghcr.io/guten-morgen1302/dialbench:latest
docker run --rm --network none ghcr.io/guten-morgen1302/dialbench:latest
```

---

## Watch the demo (1:35)

<p align="center">
  <a href="https://youtu.be/4M5qS-X4YeE">
    <img src="docs/assets/video-thumbnail.jpg" alt="DialBench demo video on YouTube" width="760">
  </a>
  <br>
  <a href="https://youtu.be/4M5qS-X4YeE">https://youtu.be/4M5qS-X4YeE</a>
</p>

Everything in the video is real command output from this repository, run offline with the built-in mock model (no API key).

---

## DialBench in 30 seconds (read this first)

**The question.** A vision model gets a single accuracy score on chart questions. That one number does not say *where* it breaks: more bars, a smaller gap between the top two, near-identical colors, clutter, or a misleading axis?

**What we built.** DialBench is a *Visual Task Factory with a difficulty dial*. It generates synthetic bar charts from known numbers, turns **one difficulty knob at a time** while keeping the data and the question fixed, and then **re-derives every answer from the image pixels** with an independent verifier before any model is tested.

**What we found** (real sweep of Gemini, 750 tasks, 30 paired charts per knob level):

- The model reads 3 to 15 bars, a 4% gap between the top two, near-identical colors, a truncated axis and deceptive truncated-axis ratio questions at **97 to 100%**.
- **Clutter is its one clear weakness**: accuracy falls from 97% to 63-80%, and at two distractor lines the drop is **-33.3 points, significant after Holm correction (p = 0.0078)**.
- Where the sample is too small to tell, the report says **"not testable at this n"** instead of claiming "no effect".

**Why you can trust it.** 124 tests pass, the verifier agrees with ground truth on **750 of 750** sweep tasks, deliberately broken verifiers are caught (**12 of 12** mutants killed), and every suite **reproduces from seeds** (`repro`).

| If you have... | Do this |
|---|---|
| 2 minutes | Watch the video above, then open [`examples/report.html`](examples/report.html) (a single offline file) |
| 10 minutes | Read [How it works](#how-it-works) and [Results](#results-real-gemini-sweep-750-tasks) below |
| 30 minutes | Run `docker build -t dialbench . && docker run --rm dialbench` ([Run it](#run-it)), then browse [`docs/`](docs/README.md) |

---

## The problem and why it matters

People pick and audit vision models for chart reading in dashboards, reports and document extraction. Existing chart benchmarks (ChartQA, PlotQA, CharXiv and collections of misleading charts motivated this work) mostly ask a large pile of unrelated questions. That makes it hard to answer the practical question: **at what difficulty does my model stop being reliable, and does a misleading axis fool it?**

DialBench's claim is narrow and checkable: *controlled single-knob sweeps with pixel-verified answers*, not a larger question set.

---

## How it works

### The pipeline

```mermaid
flowchart TD
    S([Seed]) --> SPEC["SceneSpec<br/>labels, values, style"]
    SPEC --> QA["Question + exact answer<br/>(truth exists before any pixel)"]
    SPEC --> R["Deterministic renderer<br/>matplotlib Agg"]
    R --> IMG[("PNG + sidecar<br/>axis ticks, bar boxes")]
    IMG --> V{"Independent pixel verifier<br/>re-derives the answer"}
    QA -.->|answer withheld| V
    V -->|agrees| KEEP[["Verified task set<br/>tasks.jsonl + manifest hash"]]
    V -->|"ambiguous or disagrees"| REJ[/"rejections.jsonl"/]
    KEEP --> RUN["Model runner<br/>mock or Gemini<br/>cache + spend cap"]
    RUN --> AN["Paired analysis<br/>exact McNemar + Holm"]
    AN --> REP["Single-file offline<br/>HTML report"]
    KEEP -.->|seeds| REPRO["repro: regenerate and<br/>compare manifest hash"]
```

1. **Truth before pixels.** The answer comes from the seeded spec, never from reading the image.
2. **Independent verifier.** It sees the image, the question and axis/bar position hints, **never the answer or the values**. It recovers values from the axis calibration and a task is kept only if the verifier agrees.
3. **The dial.** Every level of a base chart shares its data and question with the easiest level and differs only in one knob.
4. **Honest statistics.** Each level is compared with level 0 *on the same chart* (exact McNemar), corrected across all testable cells (Holm).
5. **Cost-safe and reproducible.** Cached, spend-capped model calls; a manifest hash lets anyone regenerate the whole suite from seeds.

### System architecture

```mermaid
flowchart TB
    subgraph IF["Interfaces"]
        CLI["CLI (Typer)<br/>generate, verify, run, repro, report"]
        JUDGE["scripts/judge_run.sh<br/>Docker entry point"]
    end
    subgraph CORE["Task factory"]
        SPEC["spec.py, questions.py<br/>seeded truth"]
        KNOBS["knobs.py, color.py<br/>5 knobs + deceptive family"]
        REND["render.py<br/>PNG + sidecar"]
        VER["verify.py<br/>pixel verifier"]
        PIPE["pipeline.py<br/>generate, verify, gates, manifest, repro"]
    end
    subgraph MODEL["Model evaluation"]
        RUNR["runner.py<br/>bounded concurrency, spend cap"]
        PROV["providers.py<br/>Gemini REST adapter"]
        CACHE["cache.py<br/>SQLite answer cache"]
        NORM["normalize.py<br/>parse and score replies"]
        MOCK["mock.py<br/>offline reference model"]
    end
    subgraph OUT["Analysis and presentation"]
        ANA["analyze.py<br/>McNemar + Holm"]
        REPT["report.py<br/>offline HTML report"]
    end
    subgraph STORE["Storage (plain files)"]
        FILES[("tasks.jsonl, verification.jsonl,<br/>manifest.json, results*.jsonl,<br/>images/, twins/")]
        SQL[("cache.sqlite")]
    end
    CLI --> PIPE
    CLI --> RUNR
    CLI --> REPT
    JUDGE --> CLI
    PIPE --> SPEC & KNOBS & REND & VER
    KNOBS --> REND
    RUNR --> PROV & CACHE & NORM
    PIPE --> MOCK
    PIPE --> FILES
    RUNR --> FILES
    CACHE --> SQL
    REPT --> ANA
    ANA --> FILES
```

Module-by-module detail: [`docs/architecture/overview.md`](docs/architecture/overview.md).

### The difficulty dial

<p align="center">
  <img src="docs/assets/difficulty-dial-montage.png" alt="Easiest vs hardest level for four knobs" width="100%">
</p>

| Knob | Levels, easiest to hardest | What changes |
|---|---|---|
| Number of bars | 3, 5, 8, 11, 15 | More categories; shared bars keep their values |
| Gap between the top two | 40%, 25%, 15%, 8%, 4% of the max | Only the second-largest bar is rescaled |
| Color similarity (legend, no axis labels) | adjacent bars 40, 25, 15, 8, 5 CIEDE2000 apart | Palette only |
| Clutter | 0, 1, 2, 4, 6 distractor lines (+ gridlines) | Distractor series drawn over the bars |
| Axis mode | zero baseline, truncated | Axis start only |
| **Deceptive family** | honest, truncated, strongly truncated axis | Same data, same ratio question; the picture overstates the ratio |

Details and invariants: [`docs/architecture/difficulty-knobs.md`](docs/architecture/difficulty-knobs.md).

### A verifier that can fail

```mermaid
flowchart TD
    A["Image + sidecar + question<br/>(no answer, no values)"] --> B["Detect left spine, tick rows<br/>and bottom spine from pixels"]
    B --> C{"Sidecar ticks match<br/>detected tick rows?"}
    C -->|no| X1["axis_mismatch (renderer bug caught)"]
    C -->|yes| D{"Lowest tick on the<br/>detected baseline?"}
    D -->|no| X1
    D -->|yes| E["Find each bar's top row<br/>from its color"]
    E --> F{"Bars end on the baseline<br/>and are clean?"}
    F -->|no| X2["dropped or axis_mismatch"]
    F -->|yes| G["Recover values by<br/>axis calibration"]
    G --> H{"Top-two gap above<br/>0.75% of image height?"}
    H -->|no| X3["dropped (ambiguous near-tie)"]
    H -->|yes| I["Verifier answer"]
    I --> J{"Agrees with the spec's<br/>answer within tolerance?"}
    J -->|yes| K["Task kept"]
    J -->|no| X4["Rejected, logged"]
```

We test the verifier by **breaking things on purpose**: shifting the axis ticks (in the renderer and sidecar together, or the sidecar alone) must be caught, and 12 hand-picked mutants of the verifier, scorer and ground-truth code must all fail the tests. Details: [`docs/architecture/verification-design.md`](docs/architecture/verification-design.md).

<p align="center">
  <img src="docs/assets/clean-twin.png" alt="Clean twin of a cluttered chart" width="80%">
</p>

For appearance-only knobs (color, clutter) the answer is verified on a **clean twin** with identical geometry, and the cluttered image the model actually sees is checked separately with a tolerant reader. A level is tagged `TASK-LIMITED` if even that reading fails.

### Deceptive charts: the picture lies, the answer does not

<p align="center">
  <img src="docs/assets/deceptive-family.png" alt="Honest, truncated and strongly truncated axes for the same data" width="100%">
</p>

The same data and the same question ("how many times larger is A than B?") on an honest and on two truncated axes. The verifier recovers the ratio through the axis calibration, **never from bar heights**, so the answer never changes. The run records whether a wrong answer matches the misleading picture.

---

## Results (real Gemini sweep, 750 tasks)

Accuracy by knob level, 30 paired bases per level (full table and statistics: [`VALIDATION_EVIDENCE.md`](VALIDATION_EVIDENCE.md)):

| Knob | L0 | L1 | L2 | L3 | L4 | Significant drop (after Holm)? |
|---|---|---|---|---|---|---|
| Number of bars | 29/30 | 29/30 | 30/30 | 30/30 | 30/30 | none; not testable at this n |
| Gap between the top two | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 | none; not testable at this n |
| Color similarity | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 | none; not testable at this n |
| **Clutter** | 29/30 | 21/30 | **19/30** | 22/30 | 24/30 | **level 2 only: -33.3 points, p = 0.0078** |
| Axis mode (zero, truncated) | 29/30 | 30/30 | | | | none; not testable at this n |
| Deceptive (honest, truncated, strong) | 30/30 | 30/30 | 30/30 | | | none; not testable at this n |

<p align="center">
  <img src="docs/assets/report-heatmap-gemini.png" alt="Heatmap of Gemini accuracy by knob level" width="88%">
</p>

**Read this honestly.**
"Not testable at this n" means fewer than 6 discordant pairs, so a significant result was impossible. It does **not** mean the model is unaffected. The clutter curve is not monotone (97, 70, 63, 73, 80%), so clutter is a real weakness but not a clean ramp. The model was **not fooled** by truncated axes on ratio questions (0 wrong answers in the deceptive suite). 38 of 750 answers were wrong, all on the knob suite. One call per task at temperature 0, so there is no repeat variance.

---

## Product tour

The CLI output below is real, captured from the demo run (mock model, offline).

| | |
|---|---|
| <img src="docs/assets/terminal-help.png" alt="dialbench --help" width="100%"><br>**Five commands:** generate, verify, run, repro, report | <img src="docs/assets/terminal-verify-table.png" alt="verify output" width="100%"><br>**Per-level gates:** agreement, rejection, degraded-image check, pixel margin |
| <img src="docs/assets/terminal-fault-injection.png" alt="fault injection tests" width="100%"><br>**The verifier can fail on purpose** (fault-injection tests) | <img src="docs/assets/terminal-repro.png" alt="repro OK" width="100%"><br>**Reproducible from seeds** (manifest hash match) |

The **single-file offline report** ([`examples/report.html`](examples/report.html), no scripts, no network):

<p align="center">
  <img src="docs/assets/report-honest-vs-truncated.png" alt="Report: same data, two charts" width="88%">
</p>
<p align="center">
  <img src="docs/assets/report-curves.png" alt="Report: accuracy curves per knob" width="88%">
</p>
<p align="center">
  <img src="docs/assets/report-paired-tests.png" alt="Report: paired tests table" width="70%">
</p>

Report anatomy and how it is built: [`docs/frontend/report.md`](docs/frontend/report.md).

---

## Presentation

**Slide deck:** [`ConsoleLog_DialBench_Deck.pdf`](docs/presentation/ConsoleLog_DialBench_Deck.pdf) (14 slides: the problem, the difficulty dial, the pixel verifier, results and honest statistics, reproducibility, limits and team).

| | |
|---|---|
| Slides (PDF) | [`docs/presentation/ConsoleLog_DialBench_Deck.pdf`](docs/presentation/ConsoleLog_DialBench_Deck.pdf) |
| Live demo | https://dialbench.vercel.app |
| Source code | https://github.com/Guten-Morgen1302/DialBench |

---|---|
| PPT file | `docs/presentation/DialBench_Deck.pptx` &nbsp;*(to be added)* |
| Slides (PDF / link) | *(to be added)* |

---

## Run it

### Judges: Docker, no network needed at run time

```bash
docker build -t dialbench .
docker run --rm dialbench
```

The container runs [`scripts/judge_run.sh`](scripts/judge_run.sh): the 124 tests, then generate, verify and `repro` for the slice, knob and deceptive suites, the mock model, and the report. It ends with `done: /tmp/dialbench_judge/report.html`. To read the report on your machine:

```bash
docker run --rm -v "$PWD/out:/out" -e OUT=/out dialbench   # on Windows Git Bash prefix MSYS_NO_PATHCONV=1
```

The real-model sweep is not re-run in Docker (it needs an API key and network). Its committed results are in [`examples/`](examples/). More: [`docs/deployment/docker.md`](docs/deployment/docker.md).

### Local

```bash
pip install -e ".[dev]"
python -m dialbench generate --suite knobs --bases 5 --out demo_knobs     # 110 paired tasks
python -m dialbench verify --out demo_knobs                               # pixel verifier, gates
python -m dialbench run --model mock --out demo_knobs                     # offline reference curve
python -m dialbench repro --out demo_knobs                                # regenerate and compare manifest
python -m dialbench report demo_knobs --out demo_report.html --open       # offline HTML report
python -m pytest                                                          # 135 tests
```

| Command | What it does |
|---|---|
| `generate` | Build the task set from seeds (`--suite slice, knobs or deceptive`, `--bases N`) |
| `verify` | Re-derive every answer from the pixels, print agreement and per-level gates |
| `run` | Ask a model the questions (`--model mock` or `gemini`), print accuracy tables |
| `repro` | Regenerate from seeds and compare the manifest hash |
| `report` | Paired McNemar + Holm analysis and a single-file offline HTML report |

Exit codes: `0` success, `1` a quality gate failed or manifest mismatch, `2` usage error, `3` partial run (spend cap reached), `4` provider or auth error. Full CLI reference: [`docs/api/cli-reference.md`](docs/api/cli-reference.md).

To run the real model, copy `.env.example` to `.env` and set `GEMINI_API_KEY` and `GEMINI_MODEL`. The key is sent in a header only and scrubbed from every error message. See [`docs/operations/security.md`](docs/operations/security.md) and [`docs/operations/cost-and-limits.md`](docs/operations/cost-and-limits.md).

---

## Validation evidence

| Evidence | Result | Where |
|---|---|---|
| Tests | **135 passed** | [`validation/pytest_log.txt`](validation/pytest_log.txt) |
| Verifier agreement and rejection | slice 100% of 191 answered (4.5% dropped as near-ties); knobs 660/660; deceptive 90/90 | [`VALIDATION_EVIDENCE.md`](VALIDATION_EVIDENCE.md) |
| Fault injection | shifted ticks (both directions, renderer+sidecar or sidecar alone), tampered manifest, malformed images | [`docs/development/testing.md`](docs/development/testing.md) |
| Mutation testing | **12 of 12** mutants killed (first run killed 9; the 3 survivors exposed real test gaps, now fixed) | [`validation/mutation_results.json`](validation/mutation_results.json) |
| Reproducibility | all three manifests reproduce from seeds (`repro`) | [`docs/operations/reproducibility.md`](docs/operations/reproducibility.md) |
| Failure cases and fixed defects | 8 documented | [`VALIDATION_EVIDENCE.md`](VALIDATION_EVIDENCE.md) sections 5 and 6 |

---

## Repository map

```text
.
├── dialbench/                 the package (~2,000 lines)
│   ├── spec.py, questions.py      seeded truth: scene spec, questions, exact answers
│   ├── knobs.py, color.py         five knobs + deceptive family, CIEDE2000 palettes
│   ├── render.py                  deterministic renderer: PNG + sidecar (+ clean twin)
│   ├── verify.py                  independent pixel verifier
│   ├── pipeline.py                generate, verify, gates, manifest, repro
│   ├── providers.py, cache.py     Gemini REST adapter, SQLite answer cache
│   ├── runner.py, normalize.py    bounded-concurrency runner with spend cap; reply scoring
│   ├── mock.py                    offline reference model (synthetic)
│   ├── analyze.py, report.py      exact McNemar + Holm, single-file HTML report
│   └── cli.py, env.py             Typer CLI, .env loader and secret scrubbing
├── tests/ 135 tests (unit, integration, fault injection, web API)
├── scripts/                   judge_run.sh, mutation_check.py, export_examples.py
├── examples/                  report.html, 13 task packages, real-sweep result logs
├── validation/                pytest log, mutation results
├── docs/                      full documentation (see below)
├── Dockerfile                 judge image (offline at run time)
├── README.md                  you are here
├── TECHNICAL_EXPLANATION.md   design and assumptions
├── VALIDATION_EVIDENCE.md     numbers and failure cases
└── DEMO_SCRIPT.md             the 2-3 minute demo shot list
```

---

## Documentation

Start at [`docs/README.md`](docs/README.md). Every section has diagrams where they help.

| Section | What you get |
|---|---|
| [Architecture](docs/architecture/README.md) | System overview, data flow, difficulty knobs, verification design, statistics |
| [API](docs/api/README.md) | CLI reference, Python API, file formats and schemas, provider adapter contract |
| [Backend](docs/backend/README.md) | Generation, pipeline and gates, model runner, cache and scoring |
| [Database](docs/database/README.md) | Storage model: output directory, SQLite cache schema, manifest hash |
| [Decisions](docs/decisions/README.md) | 11 architecture decision records with trade-offs |
| [Deployment](docs/deployment/README.md) | Docker judge image and the judge run |
| [Development](docs/development/README.md) | Setup, testing and mutation testing, contributing guide |
| [Frontend](docs/frontend/README.md) | The offline HTML report and CLI output design |
| [Operations](docs/operations/README.md) | Runbook, cost and limits, reproducibility, security |
| [Documentation audit](docs/DOCUMENTATION_AUDIT.md) | What was verified against the code, and what is still open |

---

## Hackathon submission map (five deliverables)

| Deliverable | Where |
|---|---|
| Runnable source code and setup | this README, [`Dockerfile`](Dockerfile), [`scripts/judge_run.sh`](scripts/judge_run.sh) |
| Sample outputs | [`examples/report.html`](examples/report.html), [`examples/tasks/`](examples/tasks) (13 inspectable task packages), [`examples/results/`](examples/results) |
| Validation evidence | [`VALIDATION_EVIDENCE.md`](VALIDATION_EVIDENCE.md), [`validation/`](validation) |
| Technical explanation | [`TECHNICAL_EXPLANATION.md`](TECHNICAL_EXPLANATION.md) and [`docs/`](docs/README.md) |
| Walkthrough demo | the [video](https://youtu.be/4M5qS-X4YeE), [`DEMO_SCRIPT.md`](DEMO_SCRIPT.md) |

---

## Known limits (stated, not hidden)

- **Bar charts only.** Line and pie charts, log axes, dual axes and a resolution knob are not built.
- **The verifier is not fully independent of the renderer.** It uses position hints (bar boxes, tick positions); a pixel-only axis and baseline cross-check guards against a shared bug.
- **30 bases per knob** cannot detect small effects; one call per task at temperature 0 (no repeat variance).
- **The mock model is synthetic.** Its accuracy curve is a reference for the pipeline, not evidence about any real model.
- **Color level 40** realizes 28.7 to 40 CIEDE2000 between neighbors (sRGB gamut clipping); other levels are within 5% of target.
- **Extreme clutter** (25+ lines, far above the planned 6) can make the degraded-image reading slightly wrong; that counts as a readability failure, not a silent pass.
- **Dollar figures** use an owner-supplied, unverified price table ($0.75 / $3.75 per million input / output tokens through 2026-12-31, doubling on 2027-01-01).

---

## Models, tools and reuse (full disclosure)

- **Evaluated model:** `gemini-3.8-flash` through the Gemini REST API (header auth; key in `.env`, never committed). Reference baseline: the in-repo `mock` model.
- **Built with:** Claude Code (Claude Sonnet 5.5) wrote the code and tests in an interactive session with the author, who directed scope and approved decisions. Planning used the gstack skills `office-hours` and `autoplan`. No other coding agent or model was used.
- **Libraries:** matplotlib (Agg renderer, viridis map), NumPy, Pillow, httpx, Typer, pytest. CIEDE2000 is implemented in `color.py` and checked against the published Sharma, Wu and Dalal test pairs.

---

## Team

**Team ConsoleLog**

| Name | Role |
|---|---|
| **Harsh Patil** | **Team Lead, Lead Engineer and System Architect.** Designed DialBench end to end: the seeded task engine and difficulty dial, the independent pixel verifier, the statistics, the Vercel web platform (live execution console, real-time trace, live Gemini, PDF reports) and the Docker/GHCR release. |
| Aayush Kolte | Model Evaluation and Benchmark Analysis |
| Akshat Patil | Testing, Validation and Quality Assurance |
| Deep Mehta | Documentation, Presentation and Demo |

License: MIT (declared in [`pyproject.toml`](pyproject.toml)).

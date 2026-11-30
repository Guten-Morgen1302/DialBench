# Data flow

What each command reads and writes, and how a single task moves through the system. Schemas of every file are in [../api/file-formats.md](../api/file-formats.md).

## Files per stage

```mermaid
flowchart LR
    G["generate"] -->|writes| T[("tasks.jsonl<br/>config.json<br/>images/*.png<br/>twins/*.png")]
    T --> V["verify"]
    V -->|writes| VR[("verification.jsonl<br/>rejections.jsonl<br/>manifest.json")]
    VR --> R1["run --model mock"]
    VR --> R2["run --model gemini"]
    R1 -->|writes| RM[("results.jsonl")]
    R2 -->|writes| RG[("results_gemini.jsonl<br/>cache.sqlite")]
    RM --> REP["report"]
    RG --> REP
    T --> REP
    VR --> REP
    REP -->|writes| H[("report.html<br/>(single file)")]
    VR --> RP["repro"]
    T --> RP
    RP -->|regenerates in a temp dir,<br/>compares manifest hash| OK{"match?"}
```

| Command | Reads | Writes |
|---|---|---|
| `generate` | seeds (no input files) | `tasks.jsonl`, `config.json`, `images/`, `twins/` (knob suites only) |
| `verify` | `tasks.jsonl`, `images/`, `twins/` | `verification.jsonl`, `rejections.jsonl`, `manifest.json` |
| `run --model mock` | `tasks.jsonl`, `verification.jsonl` | `results.jsonl` |
| `run --model gemini` | `tasks.jsonl`, `verification.jsonl`, `images/`, `.env` | `results_gemini.jsonl`, `cache.sqlite` |
| `repro` | `config.json`, `manifest.json` | nothing (works in a temp directory) |
| `report` | `tasks.jsonl`, `manifest.json`, `results*.jsonl`, `images/` of each directory | the HTML file you name with `--out` |

## Generate

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant C as CLI
    participant P as pipeline.generate_knobs
    participant W as Worker (process pool)
    participant K as knobs.make_task
    participant R as render.render
    participant D as Output dir
    U->>C: generate --suite knobs --bases 5 --out demo
    C->>P: generate_knobs(out, bases, seed0, suite)
    P->>W: one job per (knob, base) with seed derived from knob and base
    loop each level of that knob
        W->>K: make_task(knob, level, base_seed)
        K-->>W: spec, question with exact answer, knob metadata
        W->>R: render(spec)
        R-->>W: PNG bytes and sidecar
        opt appearance-only knob (color, clutter)
            W->>R: render(spec, clean=True)
            R-->>W: clean twin PNG and sidecar
        end
        W->>D: images/task_id.png (and twins/)
    end
    W-->>P: task rows, returned in job order
    P->>D: tasks.jsonl, config.json
    C-->>U: generated N tasks
```

The task id is the first 16 hex characters of a SHA-256 over the canonical spec, the question and the knob metadata, so identical inputs always produce identical ids.

## Verify

```mermaid
sequenceDiagram
    autonumber
    participant C as CLI
    participant P as pipeline.verify_all
    participant V as verify.verify_task
    participant D as Output dir
    C->>P: verify_all(out)
    P->>D: read tasks.jsonl
    loop each task
        P->>P: question_for_verifier(q) removes the answer
        alt task has a clean twin
            P->>V: verify_task(twin image, twin sidecar, question)
            V-->>P: gate result
            P->>V: verify_task(shown image, sidecar, question, tolerant=True)
            V-->>P: degraded-image result
        else
            P->>V: verify_task(shown image, sidecar, question)
            V-->>P: result
        end
        P->>P: compare with the spec answer (agrees)
    end
    P->>D: verification.jsonl, rejections.jsonl
    P->>P: compute_metrics, canonical records, SHA-256
    P->>D: manifest.json
    C->>C: gates_pass? exit 1 if not
```

## Run a model

```mermaid
sequenceDiagram
    autonumber
    participant C as CLI
    participant R as runner.run_real
    participant K as Cache (SQLite)
    participant A as GeminiAdapter
    participant G as Gemini API
    participant N as normalize.score
    C->>R: run_real(out, adapter, limit, budget, workers)
    loop each verified task (verifier agreed)
        R->>K: get(cache_key)
        alt cache hit
            K-->>R: stored reply and token counts
        else cache miss
            R->>R: reserve estimated cost, stop if the cap would be exceeded
            R->>A: call(prompt, image, temperature, max_tokens) in a worker thread
            A->>G: POST generateContent (key in header)
            G-->>A: reply and usage
            A-->>R: ModelResponse
            R->>K: put(reply, tokens, cost, finish_reason)
        end
        R->>N: score(question, truth, reply, labels, span)
        N-->>R: correct, wrong or unparseable
    end
    R->>R: write results_gemini.jsonl
    R-->>C: summary (calls, cache hits, spend, verdicts)
```

The mock model follows the same path through `pipeline.run_model` but never touches the network or the cache.

## Report

```mermaid
sequenceDiagram
    autonumber
    participant C as CLI
    participant Rp as report.build_report
    participant An as analyze
    participant H as report.html
    C->>Rp: build_report(dirs, out)
    Rp->>An: collect(dirs) joins tasks, results and verdicts per model
    Rp->>An: analyze_model(verdicts) for each model
    An-->>Rp: per-cell accuracy, McNemar p, Holm p, status
    Rp->>Rp: heatmap, SVG curves, findings, paired table, honest-vs-deceptive pair
    Rp->>H: one HTML file, images inlined as base64
    C-->>C: print a headline per real model
```

## Life of a task

```mermaid
stateDiagram-v2
    [*] --> Generated: seed to spec, question, PNG
    Generated --> Dropped: ambiguous near-tie or unseparable bar
    Generated --> Rejected: axis_mismatch or verifier disagrees
    Generated --> Kept: verifier agrees with the spec answer
    Kept --> Asked: sent to a model (mock or Gemini)
    Asked --> correct
    Asked --> wrong
    Asked --> unparseable: no usable ANSWER line
    Asked --> truncated: reply cut by the token limit
    Asked --> empty_reply
    Asked --> failed_call: network error after retries
    correct --> [*]
    wrong --> [*]
    unparseable --> [*]
    truncated --> [*]
    empty_reply --> [*]
    failed_call --> [*]
    Dropped --> [*]
    Rejected --> [*]
```

- **Dropped and Rejected** tasks are listed in `rejections.jsonl` and never reach a model.
- **Only `correct` and `wrong` are scored.** The other verdicts are counted separately so that a failed call or a truncated reply is never mistaken for a visual error.

Related: [verification design](verification-design.md), [database and storage model](../database/README.md).

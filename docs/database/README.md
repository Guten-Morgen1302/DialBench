# Database and storage model

DialBench has **no database server**. State is plain files in one run directory, plus one SQLite file that caches model answers and tracks spend.

| Store | What | Format |
|---|---|---|
| Run directory | Tasks, images, verification results, manifest, model results | JSONL, JSON, PNG ([file formats](../api/file-formats.md)) |
| `cache.sqlite` | One row per real model call: reply, tokens, cost | SQLite, WAL mode |
| `examples/` | Committed sample task packages and the real sweep's logs | JSON, JSONL, PNG, HTML |

```mermaid
flowchart LR
    subgraph RUN["Run directory (per suite)"]
        T[tasks.jsonl]
        I[images/ and twins/]
        V[verification.jsonl]
        M[manifest.json]
        R[results.jsonl / results_gemini.jsonl]
    end
    C[("cache.sqlite<br/>table calls")]
    RUN2["report.html"]
    T --> V --> M
    V --> R
    R --> RUN2
    R <--> C
```

## Why files and SQLite

- **Files** are inspectable, diffable and committed as evidence (`examples/results/` holds the real sweep's logs). Every stage is a pure function from files to files, which is what makes `repro` possible.
- **SQLite** is used where it earns its place: one atomic transaction per model call, safe reuse across runs, and a persistent **spend ledger**. WAL mode allows readers and the writer to coexist. It is a single file and needs no setup.

## The answer cache

Created by `Cache(path)` in [`cache.py`](../../dialbench/cache.py) at `<run dir>/cache.sqlite`.

```mermaid
erDiagram
    calls {
        TEXT key PK "SHA-256 of the full request"
        TEXT model
        INTEGER repeat_index
        TEXT text "model reply"
        INTEGER input_tokens
        INTEGER output_tokens
        REAL cost "USD at the price table in force"
        REAL created "unix time"
        TEXT finish_reason "added by an in-place migration"
    }
```

### Cache key

```mermaid
flowchart LR
    P["prompt text"] --> RH
    M["model id"] --> RH["request_hash<br/>SHA-256(prompt, model)<br/>then + SHA-256(image bytes)"]
    IMG["image PNG bytes"] --> RH
    RH --> K
    AV["adapter version (gemini-v1)"] --> K
    T["temperature"] --> K
    MT["max_tokens"] --> K
    RP["repeat index"] --> K["cache key = SHA-256 of all of these"]
```

A changed prompt, image, model, temperature, token limit, adapter version or repeat index therefore **never serves a stale answer**, while an identical rerun is entirely cache hits (`test_second_run_is_all_cache_hits_with_no_new_calls`).

### Writes, spend and migration

- `put` runs inside `with self.conn:`, one atomic transaction per call; a crash cannot leave half a row.
- `total_spend()` is `SUM(cost)` over all rows. The runner adds in-flight reservations to it when deciding whether the next call fits the budget ([cost and limits](../operations/cost-and-limits.md)).
- The `finish_reason` column was added later. `Cache.__init__` runs `ALTER TABLE ... ADD COLUMN` and ignores "already exists", so old cache files are migrated in place (`test_old_cache_files_are_migrated_in_place`).
- Cost is stored per call **at the prices in force when the call was made**; changing the price table does not rewrite history.

## The manifest hash

```mermaid
flowchart LR
    T["task rows"] --> C["one canonical record per task:<br/>spec, question + answer,<br/>knob (name, level, value, base),<br/>verifier outcome"]
    C --> J["json.dumps sorted keys,<br/>compact separators"]
    J --> N["join with newline"]
    N --> H["SHA-256 = tasks_sha256"]
```

The hash identifies the *benchmark content and its verified outcome*, which is what repeatability means here. It deliberately excludes the PNG bytes and timing (see [reproducibility](../operations/reproducibility.md)).

## Lifecycle and cleanup

| Item | Created by | Safe to delete? |
|---|---|---|
| Run directory | `generate` | Yes; regenerate from seeds with the same command |
| `cache.sqlite` | first real `run` | Yes, but you lose free reruns and the recorded spend |
| `report.html` | `report` | Yes; rebuild from the run directories |
| `demo_*`, `out_*`, `dialbench_out/` | your commands | Yes; they are in `.gitignore` and `.dockerignore` |

## Data sensitivity

All data is **synthetic**: seeded bar charts with fruit and vegetable labels and random numbers. There is no personal data, no customer data and no scraped content. The only secret the system handles is the Gemini API key ([security](../operations/security.md)), which is never written to any file in the run directory.

Related: [data flow](../architecture/data-flow.md), [model runner](../backend/model-runner.md).

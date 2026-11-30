# Cost and limits

Real-model runs cost money. DialBench is built so that you cannot spend more than you allow, and never pay twice for the same request.

## Price table

[`providers.DEFAULT_PRICES`](../../dialbench/providers.py):

| Item | Value |
|---|---|
| Input | $0.75 per million tokens |
| Output (including thinking tokens) | $3.75 per million tokens |
| Valid | through 2026-12-31 |
| After that | **doubles on 2027-01-01** to $1.50 and $7.50 |
| Source | supplied by the project owner; **not independently verified** by this tool |

> **Update the table before any run on or after 2027-01-01.** The spend guard counts with these numbers, so a stale table makes it under-count.

Cost of one call = `(input_tokens x 0.75 + output_tokens x 3.75) / 1,000,000`.

## Observed spend (real sweep)

| Run | Calls | Spend (at the table above) |
|---|---|---|
| Final sweep, 8,192 output tokens | 750 | **$2.54** (about $0.0034 per call, derived) |
| Earlier run of the same tasks, 4,096 output tokens | 750 | about $2.49; 2 replies were truncated, which is why the limit was raised |
| Configured cap | | $50 |

Figures are from [`VALIDATION_EVIDENCE.md`](../../VALIDATION_EVIDENCE.md); they are token counts multiplied by the table, not a billing statement.

## How the cap works

```mermaid
flowchart TD
    A["next task"] --> B{"cache hit?"}
    B -->|yes| C["free: use stored reply"]
    B -->|no| D["estimate = average cost so far,<br/>or 3000 x input price + 2000 x output price<br/>for the very first call"]
    D --> E{"stored spend + reserved + estimate<br/>> budget?"}
    E -->|yes| F["stop: partial run, exit code 3"]
    E -->|no| G["reserve the estimate and dispatch"]
    G --> H["call settles: real cost written to the cache,<br/>reservation released"]
```

- **Reservation**: every in-flight call holds an estimated cost, so parallel calls cannot jointly overshoot the cap.
- **First call alone**: the first request runs by itself to learn a real cost before concurrency starts.
- **Persistent ledger**: spend is the sum of costs stored in `cache.sqlite`, so it survives restarts and spans runs.
- **Abort on configuration errors**: a rejected key or unknown model aborts at once, before any further spend.

## Known caveats

- **The pre-run estimate assumes 200 tasks** when `--limit` is not given (`n_tasks = limit if limit is not None else 200` in `cli.py`). For a 750-task sweep the printed estimate is too low. The *cap* is unaffected because it is enforced from real, per-call costs.
- **Thinking tokens are output.** With reasoning models, output tokens can be many times the visible reply; this is why the default `--max-tokens` is 8192 and why truncated replies are tracked separately.
- **Changing `--max-tokens`, the prompt, the image or the model changes the cache key**, so those calls are paid again.
- **Estimates are not billing.** Check the provider's console for the authoritative bill.

## Limits that bound a run

| Limit | Value | Where |
|---|---|---|
| Spend cap | `--budget` (default $50) | `cli.py`, `runner.py` |
| Concurrency | `--workers` (default 1; 4 to 5 were used for the sweep) | `runner.py` |
| Per-request timeout | 90 s | `providers.py` |
| Retries | 2, with exponential backoff (max 30 s) plus jitter | `providers.py` |
| Output tokens | `--max-tokens` (default 8192) | `cli.py` |
| One call per task at temperature 0 | no repeats unless `--repeat` is changed | `run_real` |

Related: [runbook](runbook.md), [model runner](../backend/model-runner.md), [ADR-0008](../decisions/0008-sqlite-cache-and-spend-reservation.md).

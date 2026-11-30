# Model runner, scoring and the mock model

Source: `runner.py`, `providers.py`, `cache.py`, `normalize.py`, `mock.py`.

## `run_real`: cached, spend-capped, honest about failures

```mermaid
flowchart TD
    A["verified, kept tasks (optionally first N)"] --> B["for each task:<br/>key = cache_key(request_hash, adapter version,<br/>temperature, max_tokens, repeat)"]
    B --> C{"in cache?"}
    C -->|yes| D["use stored reply, count a cache hit"]
    C -->|no| E{"workers busy, or no call completed yet?"}
    E -->|yes| F["wait for a finished call and settle it<br/>(the first call runs alone to learn the real cost)"]
    E -->|no| G{"stored spend + reserved + estimate<br/>> budget?"}
    F --> G
    G -->|yes| P["stop: partial run (exit code 3)"]
    G -->|no| H["reserve the estimate, submit adapter.call to the thread pool"]
    H --> I["settle: write to cache, add cost, release reservation"]
    D --> V["score and store the verdict"]
    I --> V
    I -->|"AuthConfigError or ProviderError"| X["abort the run (exit code 4)"]
    I -->|"TransientError"| Y["verdict failed_call"]
```

Key properties:

- **Cache and spend accounting stay on the main thread**; only `adapter.call` runs in the pool, so there are no races on SQLite or on the budget.
- **Reservation**: before dispatch each call reserves an estimated cost (the running average so far, or a high default of `3000 x input price + 2000 x output price` for the very first call). A call is only submitted if `stored spend + reserved + estimate <= budget`. Four parallel calls therefore cannot overshoot the cap before any cost is known (a test found this bug in an early version).
- **First call alone**: until one call has completed, the loop waits for in-flight calls, so the real cost is learned before concurrency starts.
- **Second runs are free**: identical requests hit the cache, so rerunning after a partial run or a crash only pays for what is missing.

### Verdicts

| Verdict | Meaning |
|---|---|
| `correct` / `wrong` | The reply parsed and matched (or not) within tolerance. Only these are scored |
| `unparseable` | No usable `ANSWER:` line, or no single matching label or number |
| `truncated` | Unparseable **and** the finish reason was `MAX_TOKENS`: cut off by the token limit, not a visual error |
| `empty_reply` | The reply text was empty |
| `failed_call` | Network or server error after bounded retries (`TransientError`) |

On deceptive ratio tasks a `wrong` answer also records `fooled`: whether the answer is within tolerance of the *visual* ratio the truncated axis suggests.

## Scoring (`normalize.py`)

| Step | Rule |
|---|---|
| Find the answer | The **last** line matching `ANSWER: ...` (case-insensitive) wins; an empty value or an unfilled placeholder such as `<label or number>` is unparseable |
| Label questions | The reply must contain exactly one category label as a whole token; zero or several matches are unparseable |
| Numbers | Ranges like `40-50` are rejected; `%`, `$` and thousands separators are stripped; `12K` style suffixes are rejected rather than guessed |
| `read_value` | Correct within `max(2% of truth, 0.5% of the axis span)` |
| `ratio` | Correct within `max(5% of truth, 0.05)` |

The tolerances are the same functions the verifier uses (`verify.numeric_tolerance`, `verify.ratio_tolerance`).

## The mock model

`mock_reply(task)` needs no network. It draws from `Random(derive_seed(task seed, "mock"))`, so **all levels of one base use the same random draw**: if the mock is wrong at some level it stays wrong at every harder level (errors are *nested*), exactly the shape of a clean difficulty curve.

| Knob | Probability of a correct answer |
|---|---|
| `category_count` | `max(0.3, 0.97 - 0.06 x (n - 3))` |
| `axis_mode` | 0.97 for zero, 0.80 for truncated |
| `value_gap`, `color_similarity`, `clutter`, `deception` | `max(0.1, 0.97 - slope x level)` with slopes 0.09, 0.07, 0.06 and 0.30 |

On a wrong deceptive answer the mock replies with the *visual* ratio, so the `fooled` logic can be exercised offline. The mock is a **synthetic reference**: it makes the pipeline testable and the report's reference curve visible, and it is labelled as such everywhere. It is not evidence about any real model.

Related: [provider adapter](../api/provider-adapter.md), [cost and limits](../operations/cost-and-limits.md), [database](../database/README.md).

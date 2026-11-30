# Security

DialBench handles one secret (a Gemini API key) and one budget. It processes only synthetic data.

## Assets and threats

```mermaid
flowchart LR
    K["API key"] -->|leak path| L1["URL or query string"]
    K -->|leak path| L2["logs and error messages"]
    K -->|leak path| L3["git history"]
    K -->|leak path| L4["Docker image layers"]
    B["Budget"] -->|risk| O["overspend by retries or concurrency"]
    D["Model replies"] -->|risk| I["untrusted text in files and HTML"]
    P["Dependencies"] -->|risk| S["unpinned versions"]
```

## Controls

| Threat | Control | Where | Test |
|---|---|---|---|
| Key in a URL | Key sent only in the `x-goog-api-key` header | `providers.py` | `test_request_uses_header_auth_and_never_puts_the_key_in_the_url` |
| Key in logs or errors | `env.scrub` replaces the key value with `***` and masks any `key=...` query parameter; every provider error message passes through it | `env.py`, `providers.py` | `test_scrub_removes_key_values_and_query_keys`, `test_auth_error_names_the_variable_and_leaks_no_key` |
| Key in git | `.env` and `.env.*` are git-ignored; only `.env.example` (empty values) is tracked | `.gitignore` | |
| Key in the Docker image | `.dockerignore` excludes `.env` and `.env.*`; the image never receives a key | `.dockerignore`, `Dockerfile` | |
| `.env` overriding the real environment | The loader never overrides variables that are already set, and returns only the names it loaded | `env.load_dotenv` | `test_dotenv_loads_names_without_overriding` |
| Spending on a broken setup | Auth and config errors abort the run before more calls | `runner.py` | `test_auth_error_aborts_before_any_spend` |
| Overspend | Reservation-based hard cap | `runner.py` | `test_cap_stops_the_run_partial_and_spend_never_exceeds_it`, `test_concurrent_run_matches_sequential_and_never_overshoots_the_cap` |
| Untrusted model text in the report | Replies are stored truncated to 300 characters and HTML-escaped when shown | `runner.py`, `report.py` | |
| Missing key | A clear configuration error before any call | `providers.py` | `test_missing_key_is_a_config_error_before_any_call` |

## Network exposure

- Run time network egress is **only** to `generativelanguage.googleapis.com` and **only** for real-model runs.
- The mock path, the report and the Docker judge run make **no network calls**.
- The tool opens no ports and runs no server.

## Data

All data is synthetic (seeded bar charts with fruit and vegetable labels). There is no personal, customer or scraped data. The chart images and prompts are sent to the model provider during real runs; they contain nothing sensitive.

## Residual risks

| Risk | Note |
|---|---|
| `.env` is plaintext on disk | Normal for local development; keep it out of shared folders and cloud-synced directories |
| The key is in the process environment while a run is active | Visible to the same OS user |
| No dependency lockfile or hash pinning | A malicious or breaking release of a dependency would be picked up on install; see [reproducibility](reproducibility.md) |
| `cache.sqlite` stores model replies and costs | It does not store the key, but treat it as run output |
| Prices and model id are not independently verified | See [cost and limits](cost-and-limits.md) |
| No security audit has been performed | This section describes controls found in the code and tests, not a certification |

## If a key leaks

1. Revoke the key in the provider console immediately.
2. Create a new key and update `.env`.
3. If it was committed, rotate first (history rewrites do not make a leaked key safe again), then remove it from history.

Related: [provider adapter](../api/provider-adapter.md), [ADR-0009](../decisions/0009-plain-rest-gemini-adapter.md).

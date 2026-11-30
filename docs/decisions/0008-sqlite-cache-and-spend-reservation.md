# ADR-0008: SQLite answer cache and reservation-based spend cap

**Status:** Accepted

## Context

A real sweep makes hundreds of paid API calls. Reruns, crashes and concurrency must neither pay twice for the same request nor overshoot the budget, and the budget must hold even when many calls are in flight before any cost is known.

## Decision

- **Cache every call in SQLite** (WAL, one atomic transaction per call), keyed on the final request: prompt, image bytes, model, temperature, token limit, adapter version and repeat index.
- Persist **cost per call**, so total spend is `SUM(cost)` across runs.
- **Reserve** an estimated cost before dispatching a call and release it when the call settles; refuse to dispatch if `stored spend + reserved + estimate` would exceed the budget (exit code 3, partial run).
- The **first call runs alone** to learn the real cost before concurrency starts.
- Cache and accounting stay on one thread; only the network call runs in the worker pool.

## Consequences

- A rerun is free for everything already answered; a partial run can be resumed with a larger `--budget`.
- Concurrency cannot overshoot the cap. A test found that four parallel calls could pass the cap before any cost was known in an early version; the reservation and first-call-alone rules fixed it.
- Cost: the first call adds latency, and estimates can make the run stop slightly early.
- Prices are an **owner-supplied, unverified table** ($0.75 / $3.75 per million input / output tokens through 2026-12-31, doubling on 2027-01-01); the spend guard under-counts if the table is not updated after that date.

## Evidence

- `dialbench/cache.py`, `dialbench/runner.py`, `dialbench/providers.py` (`DEFAULT_PRICES`).
- `tests/test_real_runner.py`: `test_cache_key_changes_with_every_request_field`, `test_cache_persists_spend_and_is_atomic_per_call`, `test_second_run_is_all_cache_hits_with_no_new_calls`, `test_cap_stops_the_run_partial_and_spend_never_exceeds_it`, `test_concurrent_run_matches_sequential_and_never_overshoots_the_cap`.
- Real sweep: 750 calls, spend $2.54 at the owner-supplied prices; hard cap was $50.

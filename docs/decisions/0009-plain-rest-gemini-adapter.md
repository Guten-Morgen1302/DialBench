# ADR-0009: Plain REST adapter for Gemini, with the key in a header only

**Status:** Accepted

## Context

We need to call one vision model reliably, with bounded retries, no key leakage and a small dependency footprint.

## Decision

Call the Gemini REST endpoint directly with `httpx` and no vendor SDK. Send the API key only in the `x-goog-api-key` header, never in the URL. Map HTTP outcomes to three typed errors: authentication or configuration problems **abort** the run, transient failures (timeouts, 429, 5xx after two bounded retries with exponential backoff and jitter) are recorded as `failed_call` and excluded from accuracy, and anything else unexpected aborts. Scrub every error message of the key.

## Consequences

- Behavior (retries, error mapping, token accounting including thinking tokens) is explicit and testable with a mock `httpx` transport.
- A temperature rejection from the API is detected, recorded and retried once without it.
- Truncated replies are recognized from the finish reason and labelled `truncated` instead of being scored as visual errors. This was added after thinking tokens cut replies off at 2,048 and then 4,096 output tokens; the limit is now 8,192 and the final sweep had 0 truncated replies.
- Limit: one provider. The CLI accepts only `gemini` and `mock`; a new provider means a new adapter plus small changes ([provider adapter](../api/provider-adapter.md)).

## Evidence

- `dialbench/providers.py`, `dialbench/env.py`.
- `tests/test_real_runner.py`: `test_request_uses_header_auth_and_never_puts_the_key_in_the_url`, `test_retries_are_bounded_and_end_as_a_transient_failure`, `test_auth_error_names_the_variable_and_leaks_no_key`, `test_temperature_rejection_is_recorded_and_retried_once_without_it`, `test_truncated_replies_are_labelled_not_scored_as_visual_mistakes`.
- The evaluated model identifier is read from `GEMINI_MODEL`; the repository's results record `gemini-3.8-flash`. We have not independently verified that identifier or its prices.

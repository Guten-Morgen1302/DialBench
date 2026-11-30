# Provider adapter

How DialBench talks to a vision model, and how to add another one. Source: [`dialbench/providers.py`](../../dialbench/providers.py), [`dialbench/runner.py`](../../dialbench/runner.py).

## Gemini over plain REST

DialBench uses `httpx` against the REST endpoint directly, with **no vendor SDK**.

| Item | Value |
|---|---|
| Endpoint | `POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent` |
| Auth | header `x-goog-api-key: <key>` (never in the URL or query string) |
| Request | one user message with two parts: the prompt text and the PNG as `inline_data` (base64, `image/png`) |
| Generation config | `maxOutputTokens` (CLI default 8192) and `temperature` (0.0) |
| Timeout | 90 s per request |
| Adapter version | `gemini-v1` (part of the cache key) |

```json
{
  "contents": [{"role": "user", "parts": [
    {"text": "Which category has the highest value? End your reply with a final line `ANSWER: <label or number>`."},
    {"inline_data": {"mime_type": "image/png", "data": "<base64>"}}
  ]}],
  "generationConfig": {"maxOutputTokens": 8192, "temperature": 0.0}
}
```

### Response parsing

| Field read | Used for |
|---|---|
| `candidates[0].content.parts[].text` (parts flagged `thought` are skipped) | the reply text |
| `candidates[0].finishReason` | detects `MAX_TOKENS` truncation |
| `usageMetadata.promptTokenCount` | input tokens |
| `usageMetadata.candidatesTokenCount + thoughtsTokenCount` | output tokens (thinking tokens are billed as output) |
| `modelVersion` | resolved model name |

## Error handling

```mermaid
flowchart TD
    S["HTTP response or network error"] --> A{"status"}
    A -->|"401, 403"| E1["AuthConfigError DB-E201<br/>key rejected: abort the run"]
    A -->|404| E2["AuthConfigError DB-E201<br/>model not found: abort"]
    A -->|400| B{"body mentions temperature<br/>and temperature was sent?"}
    B -->|yes| R1["stop sending temperature,<br/>retry once"]
    B -->|no| E3["AuthConfigError DB-E201<br/>request rejected: abort"]
    A -->|"429 or 5xx, or network error"| C{"retries left (2)?"}
    C -->|yes| R2["sleep min(30, 2^attempt) + jitter 0..1 s,<br/>retry"]
    C -->|no| E4["TransientError DB-E203<br/>scored as failed_call"]
    A -->|"other non-200"| E5["ProviderError DB-E200: abort"]
    A -->|200| OK["parse and return ModelResponse"]
```

| Error | Effect on the run |
|---|---|
| `AuthConfigError` (`DB-E201`) | **Aborts** the run immediately so no further money is spent on a broken configuration; CLI exit code 4 |
| `ProviderError` (`DB-E200`) | Aborts, exit code 4 |
| `TransientError` (`DB-E203`) | That one task is recorded as `failed_call` and excluded from accuracy; the run continues |

Every message passes through `env.scrub`, which replaces the key with `***` and any `key=...` query parameter, so a key cannot leak into logs or error output.

## Pricing and cost

`providers.DEFAULT_PRICES` holds an **owner-supplied** price table (USD per million tokens: input 0.75, output 3.75, valid through 2026-12-31, doubling on 2027-01-01). It is not independently verified. See [operations/cost-and-limits.md](../operations/cost-and-limits.md).

## Adapter contract

The runner needs an object with:

```python
class MyAdapter:
    name = "myprovider"        # results are written to results_<name>.jsonl
    model = "model-id"         # part of the cache key

    def call(self, prompt: str, image_png: bytes, temperature: float = 0.0,
             max_tokens: int = 2048) -> ModelResponse: ...
```

`ModelResponse(text, input_tokens, output_tokens, resolved_model, finish_reason=None)`. Raise `AuthConfigError` to abort the run, `TransientError` to mark one task as failed, `ProviderError` for anything else unexpected.

### Adding a provider: what you must touch

| Step | File |
|---|---|
| Implement the adapter class | `dialbench/providers.py` |
| Let the CLI construct it (today it accepts only `gemini`, otherwise `DB-E003`) | `dialbench/cli.py`, `_run_real` |
| Map the adapter name to its results file so `report` can find it | `dialbench/analyze.py`, `RESULT_FILES` |
| Give it a color in the report | `dialbench/report.py`, `COLORS` |
| Add tests with a mock `httpx` transport (see `tests/test_real_runner.py`) | `tests/` |

Related: [model runner](../backend/model-runner.md), [security](../operations/security.md).

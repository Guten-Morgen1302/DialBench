"""Model providers over plain HTTP (httpx). The key travels in a header only, never in a URL."""

from __future__ import annotations

import base64
import random
import time
from dataclasses import dataclass

import httpx

from dialbench.env import scrub

ADAPTER_VERSION = "gemini-v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

# Price table, USD per million tokens, for gemini-3.8-flash (standard paid tier).
# Rates supplied by the project owner (not independently verified by this tool): input $0.75, output
# $3.75, where output includes thinking tokens. NOTE: these rates are valid through 2026-12-31 and
# DOUBLE to $1.50 input / $7.50 output starting 2027-01-01; update this table (or the spend guard will
# under-count) before any run on or after that date.
DEFAULT_PRICES = {"input_per_mtok": 0.75, "output_per_mtok": 3.75,
                  "source": "owner-supplied standard paid tier, valid through 2026-12-31 (doubles 2027-01-01)"}


class ProviderError(Exception):
    code = "DB-E200"


class AuthConfigError(ProviderError):
    """401, 403, a missing key or an unknown model: abort before any further spend."""

    code = "DB-E201"


class TransientError(ProviderError):
    """Timeout, 429 or 5xx after the bounded retries: the call is scored as a failure, not a model error."""

    code = "DB-E203"


@dataclass
class ModelResponse:
    text: str
    input_tokens: int
    output_tokens: int
    resolved_model: str
    finish_reason: str | None = None


class GeminiAdapter:
    name = "gemini"

    def __init__(self, model: str, api_key: str, client: httpx.Client | None = None, max_retries: int = 2,
                 sleep=time.sleep):
        if not api_key:
            raise AuthConfigError("GEMINI_API_KEY is not set; add it to .env or the environment")
        self.model = model
        self._key = api_key
        self._client = client or httpx.Client(timeout=90)
        self.max_retries = max_retries
        self._sleep = sleep
        self.supports_temperature = True

    def request_payload(self, prompt: str, image_png: bytes, temperature: float, max_tokens: int) -> dict:
        gen: dict = {"maxOutputTokens": max_tokens}
        if self.supports_temperature:
            gen["temperature"] = temperature
        return {
            "contents": [{"role": "user", "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(image_png).decode()}},
            ]}],
            "generationConfig": gen,
        }

    def call(self, prompt: str, image_png: bytes, temperature: float = 0.0, max_tokens: int = 2048) -> ModelResponse:
        url = GEMINI_URL.format(model=self.model)
        headers = {"x-goog-api-key": self._key, "content-type": "application/json"}
        attempt = 0
        while True:
            payload = self.request_payload(prompt, image_png, temperature, max_tokens)
            try:
                resp = self._client.post(url, headers=headers, json=payload)
            except httpx.HTTPError as e:
                if attempt >= self.max_retries:
                    raise TransientError(scrub(f"network error after retries: {type(e).__name__}", [self._key])) from None
                attempt += 1
                self._sleep(self._backoff(attempt))
                continue
            status = resp.status_code
            if status in (401, 403):
                raise AuthConfigError(scrub(f"HTTP {status}: key rejected for GEMINI_API_KEY", [self._key]))
            if status == 404:
                raise AuthConfigError(scrub(f"HTTP 404: model '{self.model}' not found; check GEMINI_MODEL", [self._key]))
            if status == 400:
                body = scrub(resp.text[:400], [self._key])
                if "temperature" in body.lower() and self.supports_temperature:
                    self.supports_temperature = False  # recorded; the request is retried once without it
                    continue
                raise AuthConfigError(f"HTTP 400: request rejected: {body}")
            if status == 429 or status >= 500:
                if attempt >= self.max_retries:
                    raise TransientError(f"HTTP {status} after {self.max_retries} retries")
                attempt += 1
                self._sleep(self._backoff(attempt))
                continue
            if status != 200:
                raise ProviderError(scrub(f"HTTP {status}: {resp.text[:200]}", [self._key]))
            return self._parse(resp.json())

    @staticmethod
    def _backoff(attempt: int) -> float:
        return min(30.0, 2.0 ** attempt) + random.uniform(0, 1.0)

    def _parse(self, data: dict) -> ModelResponse:
        usage = data.get("usageMetadata", {})
        out_tok = int(usage.get("candidatesTokenCount", 0)) + int(usage.get("thoughtsTokenCount", 0))
        cands = data.get("candidates") or []
        text, finish = "", None
        if cands:
            finish = cands[0].get("finishReason")
            parts = (cands[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if p.get("text") and not p.get("thought"))
        return ModelResponse(text=text, input_tokens=int(usage.get("promptTokenCount", 0)), output_tokens=out_tok,
                             resolved_model=data.get("modelVersion", self.model), finish_reason=finish)


def call_cost(resp: ModelResponse, prices: dict = DEFAULT_PRICES) -> float:
    return (resp.input_tokens * prices["input_per_mtok"] + resp.output_tokens * prices["output_per_mtok"]) / 1e6

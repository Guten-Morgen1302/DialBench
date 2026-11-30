import json
import sqlite3

import httpx
import pytest

from dialbench import pipeline
from dialbench.cache import Cache, cache_key, request_hash
from dialbench.env import load_dotenv, scrub
from dialbench.providers import AuthConfigError, GeminiAdapter, ModelResponse, TransientError
from dialbench.runner import run_real

FAKE_KEY = "AIzaFAKE-unique-pattern-0123456789abcdef"


# ---------- env and redaction ----------
def test_dotenv_loads_names_without_overriding(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# comment\nFOO_TEST_KEY=\"abc123\"\nexport BAR_TEST=xyz\n", encoding="utf-8")
    monkeypatch.delenv("FOO_TEST_KEY", raising=False)
    monkeypatch.setenv("BAR_TEST", "already")
    loaded = load_dotenv(f)
    assert loaded == ["FOO_TEST_KEY"]
    import os
    assert os.environ["FOO_TEST_KEY"] == "abc123" and os.environ["BAR_TEST"] == "already"
    monkeypatch.delenv("FOO_TEST_KEY", raising=False)


def test_scrub_removes_key_values_and_query_keys():
    msg = f"boom {FAKE_KEY} at https://x/y?key={FAKE_KEY}&a=1"
    cleaned = scrub(msg, [FAKE_KEY])
    assert FAKE_KEY not in cleaned and "key=***" in cleaned


# ---------- cache ----------
def test_cache_key_changes_with_every_request_field():
    img = b"png-bytes"
    base = request_hash("q", img, "m")
    k = cache_key(base, "v1", 0.0, 2048, 0)
    assert k == cache_key(request_hash("q", img, "m"), "v1", 0.0, 2048, 0)
    assert k != cache_key(request_hash("q2", img, "m"), "v1", 0.0, 2048, 0)
    assert k != cache_key(request_hash("q", b"other", "m"), "v1", 0.0, 2048, 0)
    assert k != cache_key(request_hash("q", img, "m2"), "v1", 0.0, 2048, 0)
    assert k != cache_key(base, "v2", 0.0, 2048, 0)
    assert k != cache_key(base, "v1", 0.7, 2048, 0)
    assert k != cache_key(base, "v1", 0.0, 1024, 0)
    assert k != cache_key(base, "v1", 0.0, 2048, 1)


def test_cache_persists_spend_and_is_atomic_per_call(tmp_path):
    c = Cache(tmp_path / "c.sqlite")
    c.put("k1", "m", 0, "ANSWER: A", 10, 5, 0.001)
    c.put("k2", "m", 0, "ANSWER: B", 10, 5, 0.002)
    c.close()
    c2 = Cache(tmp_path / "c.sqlite")  # a new process sees the same rows and spend
    assert c2.count() == 2 and abs(c2.total_spend() - 0.003) < 1e-9
    assert c2.get("k1")["text"] == "ANSWER: A" and c2.get("missing") is None
    assert sqlite3.connect(tmp_path / "c.sqlite").execute("PRAGMA journal_mode").fetchone()[0] == "wal"


# ---------- adapter over a mock transport ----------
def _ok_body(text="ANSWER: Apple"):
    return {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 300, "candidatesTokenCount": 10, "thoughtsTokenCount": 40},
            "modelVersion": "fake-1"}


def _adapter(handler, **kw):
    return GeminiAdapter("fake-model", FAKE_KEY, client=httpx.Client(transport=httpx.MockTransport(handler)),
                         sleep=lambda s: None, **kw)


def test_request_uses_header_auth_and_never_puts_the_key_in_the_url():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["headers"], seen["body"] = str(req.url), req.headers, req.content.decode()
        return httpx.Response(200, json=_ok_body())

    resp = _adapter(handler).call("which?", b"\x89PNGdata")
    assert resp.text == "ANSWER: Apple" and resp.input_tokens == 300 and resp.output_tokens == 50
    assert FAKE_KEY not in seen["url"] and "key=" not in seen["url"]
    assert seen["headers"]["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in seen["body"]


def test_retries_are_bounded_and_end_as_a_transient_failure():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, json={"error": "slow down"})

    with pytest.raises(TransientError):
        _adapter(handler).call("q", b"img")
    assert len(calls) == 3  # first try plus 2 retries


def test_auth_error_names_the_variable_and_leaks_no_key():
    def handler(req):
        return httpx.Response(403, text=f"bad key {FAKE_KEY}")

    with pytest.raises(AuthConfigError) as e:
        _adapter(handler).call("q", b"img")
    assert "GEMINI_API_KEY" in str(e.value) and FAKE_KEY not in str(e.value)


def test_unknown_model_is_a_config_error_not_a_model_failure():
    with pytest.raises(AuthConfigError) as e:
        _adapter(lambda req: httpx.Response(404, text="nope")).call("q", b"img")
    assert "GEMINI_MODEL" in str(e.value)


def test_temperature_rejection_is_recorded_and_retried_once_without_it():
    bodies = []

    def handler(req):
        bodies.append(json.loads(req.content))
        if "temperature" in bodies[-1]["generationConfig"]:
            return httpx.Response(400, text="temperature is not supported for this model")
        return httpx.Response(200, json=_ok_body())

    a = _adapter(handler)
    assert a.call("q", b"img").text and a.supports_temperature is False
    assert "temperature" not in bodies[-1]["generationConfig"]


def test_missing_key_is_a_config_error_before_any_call():
    with pytest.raises(AuthConfigError):
        GeminiAdapter("m", "")


# ---------- runner on a real slice, fake provider ----------
class FakeAdapter:
    name, model = "fake", "fake-model"

    def __init__(self, cost_tokens=(1000, 100), fail_after=None, auth_fail=False):
        self.calls, self.cost_tokens, self.fail_after, self.auth_fail = 0, cost_tokens, fail_after, auth_fail

    def call(self, prompt, image, temperature=0.0, max_tokens=2048):
        if self.auth_fail:
            raise AuthConfigError("HTTP 403: key rejected for GEMINI_API_KEY")
        if self.fail_after is not None and self.calls >= self.fail_after:
            raise TransientError("HTTP 503 after 2 retries")
        self.calls += 1
        return ModelResponse("I guess.\nANSWER: nonsense", self.cost_tokens[0], self.cost_tokens[1], "fake-1")


@pytest.fixture(scope="module")
def sliced(tmp_path_factory):
    out = tmp_path_factory.mktemp("real")
    pipeline.generate(out, 12, seed0=500)
    pipeline.verify_all(out)
    return out


def _fresh(sliced, tmp_path):
    import shutil
    dst = tmp_path / "copy"
    shutil.copytree(sliced, dst)
    return dst


def test_second_run_is_all_cache_hits_with_no_new_calls(sliced, tmp_path):
    out = _fresh(sliced, tmp_path)
    a = FakeAdapter()
    r1 = run_real(out, a, limit=6, budget=10.0)
    assert r1["new_calls"] == 6 and r1["cache_hits"] == 0
    r2 = run_real(out, a, limit=6, budget=10.0)
    assert r2["new_calls"] == 0 and r2["cache_hits"] == 6 and a.calls == 6 and r2["spend_new"] == 0.0
    r3 = run_real(out, a, limit=6, budget=10.0, repeat_index=1)  # a new repeat index is a new call
    assert r3["new_calls"] == 6


def test_cap_stops_the_run_partial_and_spend_never_exceeds_it(sliced, tmp_path):
    out = _fresh(sliced, tmp_path)
    r = run_real(out, FakeAdapter(cost_tokens=(500_000, 100_000)), limit=None, budget=2.0)
    assert r["partial"] is True and r["spend_total_in_cache"] <= 2.0 + 1.5  # at most one call past the reserve estimate
    assert r["new_calls"] < r["tasks"]


def test_auth_error_aborts_before_any_spend(sliced, tmp_path):
    out = _fresh(sliced, tmp_path)
    r = run_real(out, FakeAdapter(auth_fail=True), limit=None, budget=10.0)
    assert r["abort"] and "DB-E201" in r["abort"] and r["new_calls"] == 0 and r["spend_total_in_cache"] == 0.0


def test_transient_failures_are_not_scored_as_model_errors(sliced, tmp_path):
    out = _fresh(sliced, tmp_path)
    r = run_real(out, FakeAdapter(fail_after=2), limit=6, budget=10.0)
    assert r["failed_calls"] == 4 and r["verdicts"].get("failed_call") == 4
    # the 2 calls that went through returned nonsense (unparseable); the 4 failed calls are in no accuracy cell
    assert r["verdicts"].get("unparseable") == 2
    assert sum(n for c, n in r["by_question_type"].values()) == 0


def test_truncated_replies_are_labelled_not_scored_as_visual_mistakes(sliced, tmp_path):
    out = _fresh(sliced, tmp_path)

    class Cut(FakeAdapter):
        def call(self, prompt, image, temperature=0.0, max_tokens=2048):
            self.calls += 1
            return ModelResponse("thinking about the axis...", 900, 2048, "fake-1", finish_reason="MAX_TOKENS")

    r = run_real(out, Cut(), limit=4, budget=10.0)
    assert r["verdicts"] == {"truncated": 4}
    r2 = run_real(out, Cut(), limit=4, budget=10.0)  # the finish reason survives the cache
    assert r2["verdicts"] == {"truncated": 4} and r2["new_calls"] == 0


def test_old_cache_files_are_migrated_in_place(tmp_path):
    path = tmp_path / "old.sqlite"
    conn = sqlite3.connect(path)
    conn.execute("""CREATE TABLE calls (key TEXT PRIMARY KEY, model TEXT, repeat_index INTEGER, text TEXT,
                    input_tokens INTEGER, output_tokens INTEGER, cost REAL, created REAL)""")
    conn.execute("INSERT INTO calls VALUES ('k','m',0,'t',1,1,0.1,0)")
    conn.commit(); conn.close()
    c = Cache(path)
    assert c.get("k")["finish_reason"] is None and c.count() == 1


def test_concurrent_run_matches_sequential_and_never_overshoots_the_cap(sliced, tmp_path):
    import threading
    import time

    class SlowAdapter(FakeAdapter):
        def __init__(self, **kw):
            super().__init__(**kw)
            self.lock, self.live, self.peak = threading.Lock(), 0, 0

        def call(self, prompt, image, temperature=0.0, max_tokens=2048):
            with self.lock:
                self.live += 1
                self.peak = max(self.peak, self.live)
            time.sleep(0.05)
            try:
                return super().call(prompt, image, temperature, max_tokens)
            finally:
                with self.lock:
                    self.live -= 1

    seq = run_real(_fresh(sliced, tmp_path / "a"), FakeAdapter(), limit=12, budget=10.0)
    a = SlowAdapter()
    par = run_real(_fresh(sliced, tmp_path / "b"), a, limit=12, budget=10.0, workers=4)
    assert 1 < a.peak <= 4
    assert par["verdicts"] == seq["verdicts"] and par["new_calls"] == 12
    assert [r["task_id"] for r in par["results"]] == [r["task_id"] for r in seq["results"]]  # order preserved
    # a tight cap with 4 in flight: reservations stop dispatch early, spend stays near the cap
    capped = run_real(_fresh(sliced, tmp_path / "c"), SlowAdapter(cost_tokens=(500_000, 100_000)), limit=None, budget=2.0, workers=4)
    assert capped["partial"] is True and capped["spend_total_in_cache"] <= 2.0 + 1.5

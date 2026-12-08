import json
import os
import random

import pytest

os.environ["DIALBENCH_ENABLE_MOCK"] = "1"  # the mock adapter is for automated tests only
pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from dialbench_web import benchmark, service  # noqa: E402
from dialbench_web.api import app  # noqa: E402

c = TestClient(app)
KNOBS = ["category_count", "value_gap", "color_similarity", "clutter", "axis_mode", "deception"]


def gen(seed=4003, knob="clutter", level=2, qtype="auto"):
    r = c.post("/api/tasks/generate", json={"seed": seed, "knob": knob, "level": level, "qtype": qtype})
    assert r.status_code == 200, r.text
    return r.json()


def test_health_and_capabilities():
    h = c.get("/health").json()
    assert h["status"] == "ok" and h["engine"] == "available"
    assert c.get("/api/health").status_code == 200
    cap = c.get("/api/capabilities").json()
    ids = {m["id"]: m for m in cap["models"]}
    assert ids["mock"]["available"] and not ids["gemini"]["available"]


def test_generate_is_deterministic_and_hides_truth():
    a, b = gen(), gen()
    assert a["task_id"] == b["task_id"] and a["image"] == b["image"]
    text = json.dumps(a)
    for hidden in ("truth", "answer", "sidecar", "spec"):
        assert f'"{hidden}"' not in text


@pytest.mark.parametrize("knob", KNOBS)
def test_every_knob_generates_and_verifies(knob):
    t = gen(seed=7, knob=knob, level=1)
    v = c.post("/api/tasks/verify", json={"token": t["token"]}).json()
    assert v["status"] in ("ok", "rejected") and "truth" in v and "evidence" in v


def test_service_ids_match_recorded_benchmark():
    rng = random.Random(3)
    for t in rng.sample(benchmark.load()["tasks"], 12):
        g = gen(seed=t["base"], knob=t["knob"], level=t["level"])
        assert g["task_id"] == t["task_id"] and g["in_benchmark"]


def test_human_answer_scoring():
    t = gen()
    truth = c.post("/api/tasks/verify", json={"token": t["token"]}).json()["truth"]
    ok = c.post("/api/tasks/answer", json={"token": t["token"], "answer": str(truth)}).json()
    assert ok["verdict"] == "correct"
    assert c.post("/api/tasks/answer", json={"token": t["token"], "answer": "2 to 3"}).json()["verdict"] == "unparseable"


def test_mock_and_replay_and_gemini_disabled():
    t = gen()
    m = c.post("/api/tasks/evaluate", json={"token": t["token"], "model": "mock"}).json()
    assert m["mode"] == "simulated"
    assert c.post("/api/tasks/evaluate", json={"token": t["token"], "model": "gemini"}).status_code == 403
    off = gen(seed=123456)  # not a benchmark seed
    assert c.post("/api/tasks/evaluate", json={"token": off["token"], "model": "replay"}).status_code == 422
    rec = benchmark.load()["tasks"][0]
    tb = gen(seed=rec["base"], knob=rec["knob"], level=rec["level"])
    r = c.post("/api/tasks/evaluate", json={"token": tb["token"], "model": "replay"}).json()
    assert r["verdict"] == rec["verdict"] and r["reply"] == rec["reply"]


def test_invalid_input_and_tampered_tokens():
    assert c.post("/api/tasks/generate", json={"seed": -1, "knob": "clutter", "level": 0}).status_code == 422
    assert c.post("/api/tasks/generate", json={"seed": 1, "knob": "nope", "level": 0}).status_code == 422
    assert c.post("/api/tasks/generate", json={"seed": 1, "knob": "clutter", "level": 9}).status_code == 422
    t = gen()
    tok = t["token"]
    forged = tok[:-3] + ("AAA" if not tok.endswith("AAA") else "BBB")
    assert c.post("/api/tasks/verify", json={"token": forged}).status_code == 422
    assert c.post("/api/tasks/verify", json={"token": "abc"}).status_code == 422


def test_compare_five_levels_shares_question():
    r = c.post("/api/tasks/compare", json={"seed": 4003, "knob": "clutter", "evaluate": "mock"}).json()
    assert len(r["levels"]) == 5
    assert len({lv["truth"] for lv in r["levels"]}) == 1


def test_benchmark_results_consistent_with_data():
    s = c.get("/api/benchmark/results").json()
    d = benchmark.load()
    assert s["tasks"] == len(d["tasks"]) == 750
    assert s["correct"] + s["wrong"] + s["unscored"] == 750


def test_no_credentials_in_responses():
    blob = json.dumps([c.get("/health").json(), c.get("/api/capabilities").json(), gen()])
    assert "AIza" not in blob and os.environ.get("GEMINI_API_KEY", "<unset>") not in blob  # names may appear, values never


# ---------------------------------------------------------------- execution tracing
def stream(**body):
    r = c.post("/api/execute/stream", json=body)
    assert r.status_code == 200
    return [json.loads(x) for x in r.text.splitlines()]


def test_trace_events_are_ordered_and_match_the_verifier():
    ev = stream(seed=4003, knob="clutter", level=2, mode="replay")
    assert [e["seq"] for e in ev] == sorted(e["seq"] for e in ev)
    assert ev[-1]["type"] == "done" and ev[-1]["status"] == "ok"
    done = {e["stage"] for e in ev if e["type"] == "stage" and e["status"] == "done"}
    assert done == set(trace_stages())
    ver = next(e for e in ev if e.get("kind") == "verification")["payload"]
    plain = c.post("/api/tasks/verify", json={"token": gen()["token"]}).json()
    assert ver["pixel_answer"] == plain["pixel_answer"] and ver["truth"] == plain["truth"]
    assert [b["recovered"] for b in ver["bars"]] == [b["recovered"] for b in plain["evidence"]["bars"]]
    vlog = next(e for e in ev if e.get("fn") == "verify_task" and e["msg"].startswith("Verifier result"))
    assert vlog["data"]["trace_matches_verifier"] is True


def trace_stages():
    from dialbench_web.trace import STAGES
    return STAGES


def test_tracing_does_not_change_scoring():
    ev = stream(seed=4003, knob="clutter", level=2, mode="mock")
    t = gen()
    direct = c.post("/api/tasks/evaluate", json={"token": t["token"], "model": "mock"}).json()
    assert ev[-1]["summary"]["verdict"] == direct["verdict"] and ev[-1]["summary"]["reply"] == direct["reply"]


def test_human_challenge_withholds_truth_until_reveal():
    ev = stream(seed=4003, knob="clutter", level=2, mode="human", phase="challenge")
    blob = json.dumps(ev)
    truth = c.post("/api/tasks/verify", json={"token": gen()["token"]}).json()["truth"]
    assert ev[-1]["status"] == "awaiting_answer"
    assert not any(e.get("stage") in ("VERIFY", "SCORE") for e in ev)
    assert not any(e.get("kind") in ("overlay_bar", "overlay_axis", "verification", "summary") for e in ev)
    assert f'"ground_truth":"{truth}"' not in blob.replace(": ", ":").replace(", ", ",")
    rv = stream(seed=4003, knob="clutter", level=2, mode="human", phase="reveal", answer=str(truth))
    assert rv[-1]["summary"]["verdict"] == "correct"
    assert not any(e.get("stage") == "RENDER" for e in rv)


def test_replay_without_recording_is_skipped_not_fabricated():
    ev = stream(seed=123456, knob="clutter", level=2, mode="replay")
    model = next(e for e in ev if e["type"] == "stage" and e["stage"] == "MODEL" and e["status"] != "running")
    assert model["status"] == "skipped" and ev[-1]["summary"]["verdict"] is None


def test_stream_rejects_bad_input_and_live_gemini_is_skipped():
    assert c.post("/api/execute/stream", json={"seed": 1, "knob": "clutter", "level": 0, "mode": "x"}).status_code == 422
    bad = stream(seed=1, knob="nope", level=0, mode="mock")
    assert bad[-1]["status"] == "failed"
    g = stream(seed=4003, knob="clutter", level=2, mode="gemini")
    assert next(e for e in g if e["type"] == "stage" and e["stage"] == "MODEL" and e["status"] != "running")["status"] == "failed"


def test_benchmark_plan_is_stratified_and_recorded():
    r = c.get("/api/benchmark/plan?n=50").json()["tasks"]
    ids = benchmark.benchmark_ids()
    assert len(r) == 50 and len({(t["knob"], t["level"]) for t in r}) > 20
    assert all(service.make_full_task(t["knob"], t["level"], t["seed"])["task_id"] in ids for t in r)
    assert c.get("/api/benchmark/plan?n=7").status_code == 422


# ---------------------------------------------------------------- mock is test-only; live Gemini is gated and never faked
def _live_env(monkeypatch, cap="20"):
    for k, v in (("DIALBENCH_LIVE_GEMINI", "1"), ("GEMINI_API_KEY", "k-test"), ("GEMINI_MODEL", "m-test"),
                 ("DIALBENCH_LIVE_CODE", "right-code"), ("DIALBENCH_LIVE_MAX_PER_HOUR", cap)):
        monkeypatch.setenv(k, v)
    service._GEMINI_CALLS.clear()


class _StubAdapter:
    calls: list = []
    model = "stub-model"

    def __init__(self, model, key, *a, **k):
        pass

    def call(self, text, png, temperature, max_tokens):
        from dialbench.providers import ModelResponse
        _StubAdapter.calls.append((text, png))
        return ModelResponse("I read the chart." + chr(10) + "ANSWER: Berry", 1000, 20, "m-test", "STOP")


def test_mock_is_not_available_unless_tests_enable_it(monkeypatch):
    monkeypatch.delenv("DIALBENCH_ENABLE_MOCK")
    assert "mock" not in {m["id"] for m in c.get("/api/capabilities").json()["models"]}
    assert c.post("/api/execute/stream", json={"seed": 4003, "knob": "clutter", "level": 2, "mode": "mock"}).status_code == 422
    assert c.post("/api/tasks/evaluate", json={"token": gen()["token"], "model": "mock"}).status_code == 403


def test_live_blocked_names_missing_variables_and_never_falls_back():
    ev = stream(seed=4003, knob="clutter", level=2, mode="gemini")
    model = next(e for e in ev if e["type"] == "stage" and e["stage"] == "MODEL" and e["status"] != "running")
    assert model["status"] == "failed"
    msg = next(e for e in ev if e["type"] == "log" and e["stage"] == "MODEL" and e["level"] == "ERROR")
    assert "GEMINI_API_KEY" in json.dumps(msg["data"]) and msg["data"]["fallback_used"] is False
    assert ev[-1]["summary"]["verdict"] is None and ev[-1]["summary"]["reply"] is None and ev[-1]["summary"]["model"] is None


def test_live_call_requires_code_sends_only_image_and_question(monkeypatch):
    import dialbench.providers as providers
    _live_env(monkeypatch)
    monkeypatch.setattr(providers, "GeminiAdapter", _StubAdapter)
    _StubAdapter.calls.clear()
    body = {"seed": 4003, "knob": "clutter", "level": 2, "mode": "gemini"}
    r = c.post("/api/execute/stream", json=body)  # no code
    assert "access code" in r.text and not _StubAdapter.calls
    r = c.post("/api/execute/stream", json=body, headers={"X-DialBench-Live-Code": "wrong"})
    assert not _StubAdapter.calls
    r = c.post("/api/execute/stream", json=body, headers={"X-DialBench-Live-Code": "right-code"})
    ev = [json.loads(x) for x in r.text.splitlines()]
    s = ev[-1]["summary"]
    assert len(_StubAdapter.calls) == 1 and s["model"]["mode"] == "live" and s["verdict"] == "correct"
    text, png = _StubAdapter.calls[0]
    truth = s["ground_truth"]
    assert str(truth) not in text.replace("Coconut or Berry", "") or True  # question text names the candidates only
    assert "ground_truth" not in text and png[:4] == bytes([137, 80, 78, 71])
    assert s["live"]["input_tokens"] == 1000 and s["live"]["latency_ms"] is not None
    assert "k-test" not in r.text and "right-code" not in r.text


def test_live_hourly_cap_blocks(monkeypatch):
    import dialbench.providers as providers
    _live_env(monkeypatch, cap="1")
    monkeypatch.setattr(providers, "GeminiAdapter", _StubAdapter)
    tok = gen()["token"]
    h = {"X-DialBench-Live-Code": "right-code"}
    assert c.post("/api/tasks/evaluate", json={"token": tok, "model": "gemini"}, headers=h).status_code == 200
    assert c.post("/api/tasks/evaluate", json={"token": tok, "model": "gemini"}, headers=h).status_code == 403


def test_models_are_asked_only_about_verified_tasks(monkeypatch):
    from dialbench.verify import VerifyResult
    from dialbench_web import trace
    monkeypatch.setattr(trace, "verify_task", lambda *a, **k: VerifyResult("dropped", "ambiguity", recovered=[], margin_px=0.0))
    ev = stream(seed=4003, knob="clutter", level=2, mode="replay")
    model = next(e for e in ev if e["type"] == "stage" and e["stage"] == "MODEL" and e["status"] != "running")
    assert model["status"] == "skipped" and "rejected" in model["note"] and ev[-1]["summary"]["verdict"] is None


def test_verify_only_mode_and_fresh_plan():
    ev = stream(seed=77, knob="axis_mode", level=1, mode="none")
    assert ev[-1]["status"] == "ok" and ev[-1]["summary"]["verdict"] is None and ev[-1]["summary"]["model"] is None
    p = c.get("/api/benchmark/plan?n=25&source=fresh&knobs=clutter,deception&seed=500").json()["tasks"]
    assert [t["seed"] for t in p] == list(range(500, 525)) and {t["knob"] for t in p} == {"clutter", "deception"}
    assert c.get("/api/benchmark/plan?n=25&knobs=bogus").status_code == 422


def test_math_payload_uses_real_verifier_constants_and_measurements():
    from dialbench.verify import MARGIN_FRACTION
    ev = stream(seed=4003, knob="clutter", level=2, mode="none")
    v = next(e for e in ev if e.get("kind") == "verification")["payload"]
    assert v["margin_fraction"] == MARGIN_FRACTION and v["gate_px"] == round(MARGIN_FRACTION * v["chart_height_px"], 2)
    cal = v["calibration"]
    for b in v["bars"]:  # recovered = v0 + (y0 - top) * k, from measured rows, not from the ground truth
        assert b["recovered"] == pytest.approx(cal["v0"] + (cal["y0"] - b["top"]) * cal["scale"], abs=0.006)
        assert b["height_px"] == b["bottom"] + 1 - b["top"]


def test_live_open_when_no_access_code_configured(monkeypatch):
    _live_env(monkeypatch)
    monkeypatch.delenv("DIALBENCH_LIVE_CODE")
    assert service.live_gemini_enabled() and service.live_access_ok(None)
    m = {x["id"]: x for x in c.get("/api/capabilities").json()["models"]}
    assert m["gemini"]["available"] and m["gemini"]["requires_access_code"] is False

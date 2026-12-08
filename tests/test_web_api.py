import json
import random

import pytest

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
    assert "GEMINI_API_KEY" not in blob and "AIza" not in blob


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
    assert next(e for e in g if e["type"] == "stage" and e["stage"] == "MODEL" and e["status"] != "running")["status"] == "skipped"


def test_benchmark_plan_is_stratified_and_recorded():
    r = c.get("/api/benchmark/plan?n=50").json()["tasks"]
    ids = benchmark.benchmark_ids()
    assert len(r) == 50 and len({(t["knob"], t["level"]) for t in r}) > 20
    assert all(service.make_full_task(t["knob"], t["level"], t["seed"])["task_id"] in ids for t in r)
    assert c.get("/api/benchmark/plan?n=7").status_code == 422

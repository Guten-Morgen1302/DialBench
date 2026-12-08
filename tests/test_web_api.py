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

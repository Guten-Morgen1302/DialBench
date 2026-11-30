import io
import json

import numpy as np
import pytest
from PIL import Image

from dialbench import pipeline
from dialbench.knobs import LEVELS, make_task
from dialbench.mock import mock_reply
from dialbench.normalize import score
from dialbench.questions import question_for_verifier
from dialbench.render import render
from dialbench.verify import agrees, axis_span, ratio_tolerance, verify_task

BASES = [9000 + i for i in range(30)]


def _load(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


def test_every_level_shares_data_question_and_answer_and_only_the_axis_changes():
    for b in BASES:
        tasks = [make_task("deception", lvl, b) for lvl in range(3)]
        assert len({json.dumps(t["question"], sort_keys=True) for t in tasks}) == 1
        assert len({t["spec"].values for t in tasks}) == 1
        assert all(t["spec"].family == "deceptive_bar" for t in tasks)
        axes = [t["spec"].style_dict().get("axis_mode") for t in tasks]
        assert axes == ["zero", "truncated", "truncated"]


def test_the_asked_pair_is_the_extreme_pair_and_the_honest_ratio_is_modest():
    for b in BASES:
        t = make_task("deception", 0, b)
        vals, q = dict(zip(t["spec"].labels, t["spec"].values)), t["question"]
        assert vals[q["a"]] == max(vals.values()) and vals[q["b"]] == min(vals.values())
        assert 1.18 <= q["answer"] <= 1.62


def test_the_picture_overstates_the_ratio_more_at_each_level_but_the_answer_never_moves():
    for b in BASES:
        vis = [make_task("deception", lvl, b)["knob"]["visual_ratio"] for lvl in range(3)]
        truth = make_task("deception", 0, b)["question"]["answer"]
        assert vis[0] == pytest.approx(truth, abs=1e-3)
        assert vis[1] > truth * 1.2 and vis[2] > vis[1] and vis[2] > truth * 1.6  # visibly misleading, more so when stronger
        assert abs(vis[1] - truth) > ratio_tolerance(truth)  # a model fooled by the picture is scored wrong


def test_verifier_recovers_the_data_ratio_through_the_axis_not_the_bar_heights():
    for b in BASES[:15]:
        for lvl in range(3):
            made = make_task("deception", lvl, b)
            png, sc = render(made["spec"])
            res = verify_task(_load(png), sc, question_for_verifier(made["question"]))
            assert res.status == "ok" and agrees(made["question"], res.answer, made["question"]["answer"], axis_span(sc)), (b, lvl)
            assert abs(res.answer - made["knob"]["visual_ratio"]) > 0.05 or lvl == 0  # not the misleading ratio


@pytest.mark.parametrize("shift", [3, -3])
def test_tick_faults_on_a_deceptive_chart_are_caught(shift):
    made = make_task("deception", 2, 9100)
    q = question_for_verifier(made["question"])
    png, sc = render(made["spec"], fault_tick_shift_px=shift)
    assert verify_task(_load(png), sc, q).status == "axis_mismatch"
    png, sc = render(made["spec"], fault_sidecar_shift_px=4)
    assert verify_task(_load(png), sc, q).status == "axis_mismatch"


def test_ratio_scoring_accepts_the_truth_and_rejects_the_visual_ratio():
    made = make_task("deception", 2, 9200)
    q, truth, vis = made["question"], made["question"]["answer"], made["knob"]["visual_ratio"]
    labels, span = list(made["spec"].labels), 60.0
    assert score(q, truth, f"ANSWER: {truth:.2f}", labels, span) == "correct"
    assert score(q, truth, f"ANSWER: {vis:.2f}", labels, span) == "wrong"
    assert score(q, truth, "ANSWER: about 1.2-1.5", labels, span) == "unparseable"


def test_mock_is_fooled_more_on_deceptive_levels_and_wrong_answers_match_the_picture():
    wrong_at = [0, 0, 0]
    for b in BASES:
        for lvl in range(3):
            t = {**make_task("deception", lvl, b), "seed": b}
            t["spec"] = t["spec"].to_dict()
            t["seed"] = b
            reply = mock_reply(t)
            verdict = score(t["question"], t["question"]["answer"], reply, t["spec"]["labels"], 60.0)
            wrong_at[lvl] += verdict == "wrong"
    assert wrong_at[0] <= wrong_at[1] <= wrong_at[2] and wrong_at[2] > wrong_at[0]


def test_deceptive_suite_passes_gates_repro_and_does_not_touch_the_knob_suite(tmp_path):
    pipeline.generate_knobs(tmp_path, bases=3, seed0=0, suite="deceptive")
    manifest = pipeline.verify_all(tmp_path)
    m = manifest["metrics"]
    assert pipeline.gates_pass(m) and m["n_tasks"] if "n_tasks" in m else True
    assert manifest["n_tasks"] == 9 and m["dropped"] == 0 and m["disagreements"] == 0
    assert all(c["excluded"] == 0 for lv in m["pairs"].values() for c in lv.values())
    ok, recorded, fresh = pipeline.repro(tmp_path)
    assert ok and recorded == fresh
    assert list(LEVELS["deception"]) == ["honest", "truncated", "strongly_truncated"]

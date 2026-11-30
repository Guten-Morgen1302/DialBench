import json
from pathlib import Path

import pytest

from dialbench import pipeline
from dialbench.pipeline import compute_metrics, gates_pass, level_stats, pair_stats


def _o(knob, level, base, status="ok", agree=True, deg=True, margin=50.0):
    return {"task_id": f"{knob}{level}{base}", "qtype": "argmax", "n": 6, "status": status, "reason": None,
            "agree": agree if status == "ok" else None, "answer": "A", "recovered": [], "knob": knob, "level": level,
            "base": base, "degraded_agree": deg, "margin_px": margin}


# ---------- task-limited rule, per-level gate, pair accounting (synthetic outcomes) ----------
def test_task_limited_when_degraded_agreement_is_under_95_percent():
    outs = [_o("clutter", 3, b, deg=b >= 3) for b in range(30)]  # 27 of 30 = 90%
    assert level_stats(outs)["clutter"]["3"]["task_limited"] is True
    outs = [_o("clutter", 3, b, deg=True) for b in range(30)]
    assert level_stats(outs)["clutter"]["3"]["task_limited"] is False


def test_task_limited_when_the_median_margin_is_under_the_gate():
    outs = [_o("value_gap", 4, b, margin=3.0) for b in range(10)]
    assert level_stats(outs)["value_gap"]["4"]["task_limited"] is True
    outs = [_o("value_gap", 4, b, margin=15.0) for b in range(10)]
    assert level_stats(outs)["value_gap"]["4"]["task_limited"] is False


def test_one_bad_level_fails_the_gate_even_when_the_overall_numbers_pass():
    good = [_o("category_count", lvl, b) for lvl in range(4) for b in range(40)]
    bad_level = [_o("clutter", 4, b, status="dropped") for b in range(8)] + [_o("clutter", 4, b) for b in range(8, 30)]
    m = compute_metrics(good + bad_level)
    assert m["rejection_rate"] < 0.15 and m["agreement"] >= 0.99  # overall is fine
    assert not gates_pass(m)  # but one level dropped 27%
    assert gates_pass(compute_metrics(good))


def test_pairs_are_excluded_when_either_member_was_not_kept():
    outs = [_o("clutter", 0, 1), _o("clutter", 1, 1), _o("clutter", 1, 2, status="dropped"), _o("clutter", 0, 2),
            _o("clutter", 0, 3, agree=False), _o("clutter", 1, 3)]
    cell = pair_stats(outs)["clutter"]["1"]
    assert cell == {"pairs": 3, "usable": 1, "excluded": 2}


# ---------- a small real knob suite end to end ----------
@pytest.fixture(scope="module")
def out(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("knobs")
    pipeline.generate_knobs(path, bases=2, seed0=0)
    return path


def test_knob_suite_generates_twins_only_for_appearance_knobs(out):
    rows = [json.loads(x) for x in (out / "tasks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 2 * (5 * 4 + 2)
    for r in rows:
        assert ("twin" in r) == (r["knob"]["name"] in ("color_similarity", "clutter"))
        assert (out / r["image"]).exists()


def test_knob_suite_passes_every_gate_and_every_pair_is_usable(out):
    manifest = pipeline.verify_all(out)
    m = manifest["metrics"]
    assert gates_pass(m) and m["disagreements"] == 0 and m["dropped"] == 0
    for knob, levels in m["by_knob_level"].items():
        assert all(not c["task_limited"] for c in levels.values()), knob
    assert all(c["excluded"] == 0 for lv in m["pairs"].values() for c in lv.values())


def test_knob_suite_repro_and_mock_curve_is_nested_per_base(out):
    pipeline.verify_all(out)
    ok, recorded, fresh = pipeline.repro(out)
    assert ok and recorded == fresh
    res = pipeline.run_model(out, "mock")
    assert res["by_knob_level"] and any(k.startswith("clutter:") for k in res["by_knob_level"])
    tasks = {json.loads(x)["task_id"]: json.loads(x) for x in (out / "tasks.jsonl").read_text(encoding="utf-8").splitlines()}
    verdicts = {}
    for line in (out / "results.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        k = tasks[r["task_id"]]["knob"]
        verdicts[(k["name"], k["base"], k["level"])] = r["verdict"] == "correct"
    for (name, base, level), correct in verdicts.items():
        if level > 0 and correct:  # same random draw per base: correct on the harder level implies correct on level 0
            assert verdicts[(name, base, 0)], (name, base, level)

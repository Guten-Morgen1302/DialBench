import pytest

from dialbench import pipeline
from dialbench.analyze import NOT_TESTABLE, analyze_model, collect, first_significant_drop, headline, holm, mcnemar_exact
from dialbench.report import build_report


def test_mcnemar_exact_matches_hand_computed_values():
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(0, 6) == pytest.approx(2 / 64)
    assert mcnemar_exact(1, 5) == pytest.approx(2 * 7 / 64)
    assert mcnemar_exact(10, 1) == pytest.approx(2 * 12 / 2048)
    assert mcnemar_exact(5, 5) == 1.0 and mcnemar_exact(3, 9) == mcnemar_exact(9, 3)


def test_holm_is_monotone_capped_and_matches_a_worked_example():
    assert holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])  # 3*.01, max(.06,2*.03), .06
    assert holm([0.5, 0.9]) == [1.0, 1.0] and holm([]) == []


def _verdicts(knob, levels, wrong_at):
    """30 bases; level 0 always correct; at each level the bases in wrong_at[level] are wrong."""
    v = {}
    for b in range(30):
        for lv in range(levels):
            bad = lv > 0 and b in wrong_at.get(lv, ())
            v[(knob, lv, b)] = {"verdict": "wrong" if bad else "correct", "reply": ""}
    return v


def test_cells_with_too_few_discordant_pairs_are_labelled_not_testable_and_stay_out_of_holm():
    v = _verdicts("clutter", 3, {1: set(range(2)), 2: set(range(12))})
    cells = analyze_model(v)
    assert cells[("clutter", 1)]["status"] == NOT_TESTABLE and cells[("clutter", 1)]["p_holm"] is None
    assert cells[("clutter", 2)]["status"] == "significant drop" and cells[("clutter", 2)]["p_holm"] < 0.05
    assert first_significant_drop(cells, "clutter") == 2


def test_unscored_replies_are_excluded_from_pairs_not_counted_wrong():
    v = _verdicts("clutter", 2, {1: set(range(10))})
    v[("clutter", 1, 0)]["verdict"] = "truncated"  # base 0 was a would-be discordant pair: it must drop out
    cell = analyze_model(v)[("clutter", 1)]
    assert cell["pairs"] == 29 and cell["b"] == 9 and cell["excluded"] == 1


def test_headline_reports_a_gap_only_when_significant():
    flat = analyze_model({**_verdicts("deception", 3, {})})
    assert headline("m", flat).startswith("No significant honest-vs-deceptive gap")
    gap = analyze_model(_verdicts("deception", 3, {1: set(range(15)), 2: set(range(20))}))
    assert "points less accurate on deceptive charts" in headline("m", gap)


def test_report_is_a_single_offline_file_with_both_suites(tmp_path):
    k, d = tmp_path / "k", tmp_path / "d"
    pipeline.generate_knobs(k, bases=3, seed0=0)
    pipeline.generate_knobs(d, bases=3, seed0=0, suite="deceptive")
    for out in (k, d):
        pipeline.verify_all(out)
        pipeline.run_model(out, "mock")
    res = build_report([k, d], tmp_path / "r.html")
    page = (tmp_path / "r.html").read_text(encoding="utf-8")
    assert res["models"] == ["mock"] and "synthetic reference" in page
    assert "<script" not in page and "http://" not in page and "https://" not in page
    assert page.count("data:image/png;base64,") == 2  # hero pair, inlined
    assert "No real-model results found" in page
    assert collect([k, d])["models"]["mock"]

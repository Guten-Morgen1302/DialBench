import io

import numpy as np
import pytest
from PIL import Image

from dialbench.color import adjacent_delta_es, delta_e2000, similar_palette
from dialbench.knobs import KNOBS, LEVELS, ORDERED, make_task
from dialbench.questions import question_for_verifier
from dialbench.render import render
from dialbench.spec import SceneSpec, make_spec, make_style
from dialbench.verify import agrees, axis_span, verify_task

BASES = [7000 + i for i in range(40)]


def _load(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


# ---------- colour maths ----------
def test_ciede2000_matches_published_reference_pairs():
    # Sharma, Wu and Dalal (2005) test data
    assert delta_e2000((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485)) == pytest.approx(2.0425, abs=1e-4)
    assert delta_e2000((50.0, 2.5, 0.0), (50.0, 0.0, -2.5)) == pytest.approx(4.3065, abs=1e-4)


@pytest.mark.parametrize("target", [25, 15, 8, 5])
def test_palette_adjacent_distance_hits_the_target_within_15_percent(target):
    es = adjacent_delta_es(similar_palette(8, target))
    assert all(abs(e - target) / target <= 0.15 for e in es), es


def test_easiest_palette_is_far_apart_even_where_the_gamut_clips():
    es = adjacent_delta_es(similar_palette(8, 40))
    assert min(es) >= 25 and max(es) <= 41


def test_adjacent_palette_colours_are_distinct_pixels():
    for target in LEVELS["color_similarity"]:
        pal = similar_palette(8, target)
        assert all(sum(abs(a - b) for a, b in zip(c1, c2)) >= 6 for c1, c2 in zip(pal, pal[1:]))


# ---------- pair invariants ----------
@pytest.mark.parametrize("knob", KNOBS)
def test_every_level_of_a_base_shares_the_question_and_the_answer(knob):
    for b in BASES:
        tasks = [make_task(knob, lvl, b) for lvl in range(len(LEVELS[knob]))]
        sig = {(t["question"]["qtype"], t["question"].get("label"), t["question"].get("a"), t["question"].get("b"),
                str(t["question"]["answer"])) for t in tasks}
        assert len(sig) == 1, (knob, b, sig)
        assert len({t["knob"]["base"] for t in tasks}) == 1


def test_category_count_keeps_base_categories_and_adds_only_smaller_values():
    for b in BASES:
        levels = [make_task("category_count", lvl, b)["spec"] for lvl in range(5)]
        base = levels[0]
        second = sorted(base.values)[-2]
        for spec in levels[1:]:
            assert spec.labels[:3] == base.labels and spec.values[:3] == base.values
            assert all(v < second for v in spec.values[3:])
        assert [s.n for s in levels] == LEVELS["category_count"]


def test_value_gap_changes_only_the_second_largest_and_keeps_the_order():
    for b in BASES:
        specs = [make_task("value_gap", lvl, b)["spec"] for lvl in range(5)]
        top = max(specs[0].values)
        for spec, gap in zip(specs, LEVELS["value_gap"]):
            vals = list(spec.values)
            assert max(vals) == top
            second = sorted(vals)[-2]
            assert abs((top - second) / top - gap) < 0.01
            assert vals.index(top) == specs[0].values.index(top)
            others = [v for v in vals if v not in (top, second)]
            assert all(v < second for v in others)
        rest = [sorted(v for v in s.values if v != max(s.values))[:-1] for s in specs]
        assert all(r == rest[0] for r in rest)


@pytest.mark.parametrize("knob", ["color_similarity", "clutter", "axis_mode"])
def test_data_are_untouched_by_appearance_and_axis_knobs(knob):
    for b in BASES:
        specs = [make_task(knob, lvl, b)["spec"] for lvl in range(len(LEVELS[knob]))]
        assert all(s.values == specs[0].values and s.labels == specs[0].labels for s in specs)


def test_slice_spec_hash_is_unchanged_by_the_style_extension():
    s = make_spec(7)
    assert "style" not in s.to_dict()
    assert s.spec_hash() == make_spec(7).spec_hash()


# ---------- rendering of the new structures ----------
def test_truncated_axis_starts_above_zero_and_zero_axis_starts_at_zero():
    zero, trunc = make_task("axis_mode", 0, 7100)["spec"], make_task("axis_mode", 1, 7100)["spec"]
    t0 = [t["value"] for t in render(zero)[1]["axis"]["ticks"]]
    t1 = [t["value"] for t in render(trunc)[1]["axis"]["ticks"]]
    assert t0[0] == 0 and t1[0] > 0 and t1[0] < min(trunc.values)


def test_clean_twin_keeps_the_geometry_but_not_the_decoration():
    spec = make_task("clutter", 4, 7200)["spec"]
    png, sc = render(spec)
    twin_png, twin_sc = render(spec, clean=True)
    assert [t["y_px"] for t in sc["axis"]["ticks"]] == [t["y_px"] for t in twin_sc["axis"]["ticks"]]
    assert [(b["x0"], b["x1"]) for b in sc["bars"]] == [(b["x0"], b["x1"]) for b in twin_sc["bars"]]
    assert png != twin_png
    cs = make_task("color_similarity", 4, 7200)["spec"]
    assert render(cs)[1]["bars"][0]["color"] != render(cs, clean=True)[1]["bars"][0]["color"]


# ---------- verifier on the new knobs ----------
def test_truncated_axis_is_read_correctly_and_faults_are_caught():
    spec = make_task("axis_mode", 1, 7300)["spec"]
    q = {"qtype": "read_value", "label": spec.labels[2]}
    png, sc = render(spec)
    res = verify_task(_load(png), sc, q)
    assert res.status == "ok" and abs(res.answer - spec.values[2]) < 0.3
    for shift in (3, -3):  # drawn ticks and sidecar both shifted: only the pixel-only baseline check can catch it
        png, sc = render(spec, fault_tick_shift_px=shift)
        assert verify_task(_load(png), sc, q).status == "axis_mismatch", shift
    png, sc = render(spec, fault_sidecar_shift_px=4)
    assert verify_task(_load(png), sc, q).status == "axis_mismatch"


def test_clutter_needs_the_clean_twin_and_the_degraded_check_reads_the_shown_image():
    strict_ok = tol_ok = clean_ok = 0
    for b in BASES[:10]:
        made = make_task("clutter", 4, b)
        spec, q = made["spec"], made["question"]
        qv = question_for_verifier(q)
        png, sc = render(spec)
        twin_png, twin_sc = render(spec, clean=True)
        good = lambda r, s: r.status == "ok" and agrees(q, r.answer, q["answer"], axis_span(s))  # noqa: E731
        strict_ok += good(verify_task(_load(png), sc, qv), sc)
        tol_ok += good(verify_task(_load(png), sc, qv, tolerant=True), sc)
        clean_ok += good(verify_task(_load(twin_png), twin_sc, qv), twin_sc)
    assert strict_ok == 0 and tol_ok == 10 and clean_ok == 10


def test_unreadable_clutter_is_counted_against_readability_and_tags_the_level():
    """Beyond the planned maximum the degraded read can be missing or slightly wrong (a line hides a bar top).
    Either way it counts as a failure, the level is tagged task-limited, and the gate (clean twin) is unaffected."""
    from dialbench.pipeline import level_stats

    for k in (25, 60):
        outs = []
        for b in BASES[:12]:
            made = make_task("clutter", 4, b)
            spec = SceneSpec("bar", made["spec"].labels, made["spec"].values, made["spec"].seed,
                             make_style(clutter=k, gridlines=True))
            png, sc = render(spec)
            q = made["question"]
            res = verify_task(_load(png), sc, question_for_verifier(q), tolerant=True)
            read_ok = res.status == "ok" and agrees(q, res.answer, q["answer"], axis_span(sc))
            twin_png, twin_sc = render(spec, clean=True)
            gate = verify_task(_load(twin_png), twin_sc, question_for_verifier(q))
            assert gate.status == "ok" and agrees(q, gate.answer, q["answer"], axis_span(twin_sc))  # gate unaffected
            outs.append({"knob": "clutter", "level": 4, "base": b, "status": "ok", "agree": True,
                         "degraded_agree": bool(read_ok), "margin_px": None})
        assert level_stats(outs)["clutter"]["4"]["task_limited"] is True, k


def test_fifteen_categories_are_separable():
    for b in BASES[:8]:
        made = make_task("category_count", 4, b)
        png, sc = render(made["spec"])
        res = verify_task(_load(png), sc, question_for_verifier(made["question"]))
        assert res.status == "ok" and agrees(made["question"], res.answer, made["question"]["answer"], axis_span(sc))

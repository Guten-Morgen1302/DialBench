"""Tests added after the mutation check showed three verifier changes the suite did not notice."""
import io

import numpy as np
from PIL import Image

from dialbench.render import render
from dialbench.spec import make_spec
from dialbench.verify import agrees, detect_axis, verify_task

Q = {"qtype": "argmax"}


def _chart(seed=7):
    png, sc = render(make_spec(seed))
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).copy(), sc


def test_bars_floating_above_the_baseline_are_rejected():
    arr, sc = _chart()
    assert verify_task(arr, sc, Q).status == "ok"
    _, _, base = detect_axis(arr)
    arr[base[0] - 8: base[0], 12:, :] = 255  # erase the bottom of every bar: they no longer touch the axis
    assert verify_task(arr, sc, Q).status == "axis_mismatch"


def test_ratio_agreement_has_a_real_tolerance():
    q = {"qtype": "ratio"}
    assert agrees(q, 1.52, 1.50, 100.0)
    assert not agrees(q, 2.00, 1.50, 100.0)
    assert not agrees(q, 1.00, 1.50, 100.0)


def test_strict_mode_drops_a_bar_that_is_only_partly_covered():
    arr, sc = _chart()
    _, _, base = detect_axis(arr)
    bar = sc["bars"][0]
    w = bar["x1"] - bar["x0"]
    lo, hi = int(bar["x0"] + 0.3 * w), int(bar["x1"] - 0.3 * w)
    cut = lo + int(0.4 * (hi - lo + 1))
    arr[base[0] - 6, lo:cut, :] = (10, 10, 10)  # a marker covering about 40% of the measured strip on one row
    assert verify_task(arr, sc, Q).status == "dropped"
    assert verify_task(arr, sc, Q, tolerant=True).status == "ok"

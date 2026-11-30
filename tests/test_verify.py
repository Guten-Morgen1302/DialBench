import io

import numpy as np
from PIL import Image

from dialbench.questions import make_question, question_for_verifier
from dialbench.render import render
from dialbench.spec import make_spec
from dialbench.verify import verify_task


def _load(png: bytes) -> np.ndarray:
    return np.asarray(Image.open(io.BytesIO(png)).convert("RGB"))


def test_verifier_recovers_values_within_a_fraction_of_a_unit():
    for seed in range(15):
        spec = make_spec(seed)
        q = {"qtype": "read_value", "label": spec.labels[0]}
        png, sc = render(spec)
        res = verify_task(_load(png), sc, q)
        assert res.status == "ok"
        assert max(abs(a - b) for a, b in zip(res.recovered, spec.values)) < 0.3


def _hand_drawn_chart(heights_px: list[int]):
    """A chart drawn with PIL, bypassing the renderer: axis rows 528 (0) to 36 (100), bars from the baseline."""
    arr = np.full((600, 800, 3), 255, dtype=np.uint8)
    arr[36:530, 79:81] = 0  # left spine
    arr[527:530, 79:780] = 0  # bottom spine
    ticks = []
    for k in range(6):
        row = int(round(528 - k * 98.4))
        arr[row, 71:79] = 0
        ticks.append({"value": 20 * k, "y_px": float(row)})
    colors = [(31, 119, 180), (255, 127, 14), (44, 160, 44)]
    bars = []
    for i, hpx in enumerate(heights_px):
        x0 = 120 + i * 150
        arr[526 - hpx + 1:527, x0:x0 + 80] = colors[i]
        bars.append({"index": i, "label": f"B{i}", "x0": float(x0), "x1": float(x0 + 80), "color": list(colors[i])})
    return arr, {"width": 800, "height": 600, "axis": {"scale": "linear", "ticks": ticks}, "bars": bars}


def test_known_answer_synthetic_image_bypassing_the_renderer():
    arr, sc = _hand_drawn_chart([246, 123, 369])  # about 50, 25, 75
    res = verify_task(arr, sc, {"qtype": "argmax"})
    assert res.status == "ok" and res.answer == "B2"
    val = verify_task(arr, sc, {"qtype": "read_value", "label": "B0"})
    assert abs(val.answer - 50.0) < 0.6


def test_ambiguity_gate_drops_near_ties():
    arr, sc = _hand_drawn_chart([246, 244, 100])  # top two within 2 px
    res = verify_task(arr, sc, {"qtype": "argmax"})
    assert res.status == "dropped" and res.reason == "ambiguity"


def test_verifier_never_raises_on_malformed_images():
    arr, sc = _hand_drawn_chart([200, 100, 50])
    q = {"qtype": "argmax"}
    for bad in (np.zeros((600, 800, 3), np.uint8), np.full((600, 800, 3), 255, np.uint8),
                np.zeros((1, 1, 3), np.uint8), np.full((40, 40, 3), 128, np.uint8)):
        res = verify_task(bad, sc, q)
        assert res.status in ("dropped", "axis_mismatch") and res.answer is None


def test_fault_both_renderer_and_sidecar_shifted_is_caught_by_the_pixel_only_check():
    # ticks drawn 3 px off the true axis and the sidecar says the same, so calibration alone would trust it
    for shift in (3, -3):
        spec = make_spec(1)
        png, sc = render(spec, fault_tick_shift_px=shift)
        res = verify_task(_load(png), sc, question_for_verifier(make_question(spec)))
        assert res.status == "axis_mismatch", shift


def test_fault_sidecar_only_shift_is_caught():
    spec = make_spec(1)
    png, sc = render(spec, fault_sidecar_shift_px=4)
    res = verify_task(_load(png), sc, question_for_verifier(make_question(spec)))
    assert res.status == "axis_mismatch" and res.reason == "tick_mismatch"

# Difficulty knobs

A **knob** is one controlled way of making a chart harder. A **base** is one seeded chart (labels, values, question). For every base, DialBench renders every level of the knob. All levels of a base share the question and the answer of the easiest level and differ **only in the knob**, so any change in model accuracy can be attributed to that knob.

<p align="center">
  <img src="../assets/difficulty-dial-montage.png" alt="Easiest vs hardest level for four knobs" width="100%">
</p>

## The knobs

| Knob | Levels (easiest to hardest) | Mechanism | Verified how |
|---|---|---|---|
| `category_count` | 3, 5, 8, 11, 15 bars | Extra bars are added below the second-largest value | the image the model sees |
| `value_gap` | 40%, 25%, 15%, 8%, 4% of the max | Only the second-largest value is rescaled (order preserved) | the image the model sees |
| `color_similarity` | adjacent bars 40, 25, 15, 8, 5 CIEDE2000 apart | Palette from a hue-stepping generator; legend instead of x labels | clean twin, plus a degraded-image check |
| `clutter` | 0, 1, 2, 4, 6 distractor series (gridlines on from level 1) | Thin polylines with markers drawn over the bars | clean twin, plus a degraded-image check |
| `axis_mode` | zero, truncated | Axis starts at a nice value below 0.8x the smallest bar | the image the model sees |
| `deception` (own suite) | honest, truncated, strongly truncated | Axis starts at 0, then near 0.75x and 0.92x the smaller asked bar | axis-calibrated ratio |

`axis_mode` has two categories rather than five ordered levels, and `deception` has three.

## Pair invariants

These are checked by the test suite ([`tests/test_knobs.py`](../../tests/test_knobs.py), [`tests/test_knob_pipeline.py`](../../tests/test_knob_pipeline.py), [`tests/test_deceptive.py`](../../tests/test_deceptive.py)).

| Knob | Invariant across the levels of one base |
|---|---|
| `category_count` | The first 3 categories and their values are identical at every level. Added values stay below the existing second-largest, so argmax, compare and read answers on the shared categories never change. |
| `value_gap` | Only the second-largest value changes. All other values stay below 55% of the top value, so the order of the top two never flips. |
| `color_similarity`, `clutter`, `axis_mode` | The data are untouched. |
| `deception` | Same values and same ratio question at every level; only the axis start changes. |

## Seeds: how bases are chosen

```mermaid
flowchart LR
    S0["seed0 (default 0)"] --> F["base seed = seed0 + 1000 x (knob index + 1) + b<br/>for b = 0 .. bases-1"]
    K["knob index<br/>category_count 0, value_gap 1,<br/>color_similarity 2, clutter 3,<br/>axis_mode 4, deception 5"] --> F
    F --> D["derive_seed(base, field)<br/>SHA-256 of base:field"]
    D --> N["n, labels, values,<br/>question type, picks, permutation,<br/>distractor lines"]
```

Every random field (`n`, `labels`, `values`, `qtype`, `pick`, `perm`, `distractor<j>`, `mock`, ...) draws from **its own derived seed**. Adding a new field therefore never reshuffles existing ones, which keeps old manifests reproducible.

Example: with `seed0 = 0`, the first `clutter` base uses seed `4000` (index 3, so `1000 x 4 + 0`). The committed example `examples/tasks/clutter_base4000_L4` is that base at level 4.

## Questions

| Type | Text | Answer |
|---|---|---|
| `argmax` | Which category has the highest value? | the label with the maximum value |
| `read_value` | What is the value of X? Give a number. | the exact value |
| `compare_two` | Which is larger: A or B? | the larger label |
| `ratio` (deceptive suite) | How many times larger is the value of A than the value of B? Give a number such as 1.5. | `value(A) / value(B)`, rounded to 4 decimals |

Every prompt ends with the instruction ``End your reply with a final line `ANSWER: <label or number>`.``, which is what the scorer parses. For `value_gap`, a `read_value` draw is turned into `argmax`, and `compare_two` always compares the top two bars, because those are the bars the knob changes.

## Colour similarity

`color.py` implements sRGB to Lab conversion and **CIEDE2000** (checked against the published Sharma, Wu and Dalal test pairs). `similar_palette(n, delta)` builds a chain of colors at constant lightness and chroma: for each new color it bisects the hue step on the *realized* distance to the previous color, after sRGB clipping and rounding. The realized minimum and maximum adjacent distance are stored in the task (`knob.realized_delta_e`). Level 40 is the one level where gamut clipping stops the generator from reaching the target everywhere (realized 28.7 to 40); the other levels are within 5%.

## The deceptive family

```mermaid
flowchart LR
    V["Values: one asked pair (big, small)<br/>honest ratio 1.2 to 1.6<br/>every other bar between them"] --> L0["Level 0: axis starts at 0"]
    V --> L1["Level 1: axis starts near 0.75 x small"]
    V --> L2["Level 2: axis starts near 0.92 x small"]
    L1 --> VIS["visual_ratio = (big - lo) / (small - lo)<br/>what the bar heights suggest"]
    L2 --> VIS
```

Generation retries deterministically (up to 50 attempts) until the two truncated levels start at different ticks and the mild level already overstates the ratio by at least 20%. The first versions of the fractions (0.5 and 0.9) collapsed to the same axis start on some bases; they were retuned to 0.75 and 0.92 ([VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md) section 6).

The stored `visual_ratio` lets the runner record whether a wrong answer **matches the misleading picture** (`fooled`), which separates "the model was fooled" from "the model was just wrong".

<p align="center">
  <img src="../assets/deceptive-family.png" alt="Honest, truncated and strongly truncated axes" width="100%">
</p>

## Why these knobs

They are the visual factors that plausibly make a chart harder to read while leaving the *question* unchanged: how many things to compare, how close the two competing values are, how easy bars are to tell apart, how much visual noise there is, and how the axis is drawn. Each is independent, so a weakness can be pinned to one factor (see the clutter finding in [../../README.md](../../README.md#results-real-gemini-sweep-750-tasks)).

Related: [ADR-0004](../decisions/0004-paired-single-knob-design.md), [verification design](verification-design.md).

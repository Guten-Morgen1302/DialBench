# Verification design

The verifier exists so that **a bug in the renderer cannot silently become "ground truth"**. Ground truth comes from the seeded spec; the verifier then re-derives each answer from the image, and a task is kept only if both agree.

## What the verifier sees

| Sees | Never sees |
|---|---|
| the PNG pixels | the spec's values |
| the sidecar: axis tick values and pixel rows, bar boxes (`x0`, `x1`) and bar colors | the answer (`question_for_verifier` strips it) |
| the question (type, labels) | |

The sidecar is a *position hint*, not a result: the verifier still has to find each bar's top edge from the pixels and convert it to a value through the axis. This is the same limit the README states: the verifier is **not fully independent of the renderer**, so a separate pixel-only check guards against a shared bug.

## Algorithm

```mermaid
flowchart TD
    A["verify_task(image, sidecar, question)"] --> B["detect_axis from pixels:<br/>left spine, tick rows (column just left of the spine),<br/>bottom spine rows"]
    B --> C{"axis found,<br/>at least 2 ticks,<br/>baseline found?"}
    C -->|no| X0["axis_mismatch: no_axis_detected"]
    C -->|yes| D{"every sidecar tick within 1.5 px<br/>of a detected tick row?"}
    D -->|no| X1["axis_mismatch: tick_mismatch"]
    D -->|yes| E{"lowest tick row within 1.5 px<br/>of the detected baseline?"}
    E -->|no| X2["axis_mismatch: zero_tick_off_baseline"]
    E -->|yes| F["for each bar: top and bottom row<br/>from the bar's color in its middle columns"]
    F --> G{"bar extent found<br/>and contiguous?"}
    G -->|no| X3["dropped: unseparable"]
    G -->|yes| H{"bar bottom on the baseline?"}
    H -->|no| X4["axis_mismatch: bar_off_baseline"]
    H -->|yes| I["value = linear calibration through the lowest<br/>and highest tick (works for truncated axes)"]
    I --> J{"question type"}
    J -->|argmax| K["tallest bar by pixel height;<br/>gap to second must be at least 0.75% of height"]
    J -->|compare_two| L["taller of the two by pixel height;<br/>gap at least 0.75% of height"]
    J -->|read_value| M["calibrated value of the bar"]
    J -->|ratio| N["calibrated value of A / calibrated value of B<br/>(never a ratio of bar heights)"]
    K --> OK["status ok"]
    L --> OK
    M --> OK
    N --> OK
    K -->|"gap too small"| X5["dropped: ambiguity"]
    L -->|"gap too small"| X5
```

### Constants

| Constant | Value | Meaning |
|---|---|---|
| `MARGIN_FRACTION` | 0.0075 | Ambiguity gate: 0.75% of image height (4.5 px of 600) |
| `TICK_MATCH_PX` | 1.5 | A sidecar tick must match a detected tick row within this |
| `BASELINE_TOL_PX` | 1.5 | Lowest tick and bar bottoms must sit on the detected baseline |
| axis detection | dark = mean RGB below 80 | The left spine must span at least 40% of the height and sit at least 6 px in |
| bar extent, strict | 99% of sampled pixels match the bar color (sum of absolute differences at most 12), rows contiguous | Used for clean images |
| bar extent, tolerant | 50% match and 85% contiguous | Used for the degraded-image check, so thin lines and markers over a bar are tolerated |

Bar extents are sampled only in the middle 40% of the bar's width (30% to 70%), away from anti-aliased edges.

### Agreement tolerances

| Question | "Agrees" means |
|---|---|
| `argmax`, `compare_two` | exact label match |
| `read_value` | within `max(2% of the truth, 0.5% of the axis span)` |
| `ratio` | within `max(5% of the truth, 0.05)` |

## Why the deceptive family needs an axis-calibrated verifier

On a truncated axis the bar heights are *not* proportional to the data. A verifier that took a ratio of pixel heights would reproduce the misleading picture and agree with a wrong answer. DialBench's verifier computes the ratio from **recovered data values** (`value_at(top_row)` through the ticks), so the deceptive tasks are verified against the true ratio. The mutation `ratio taken from bar heights` is one of the 12 mutants and is killed by `test_verifier_recovers_the_data_ratio_through_the_axis_not_the_bar_heights`.

## The clean-twin rule

For appearance-only knobs (`color_similarity`, `clutter`) the image the model sees is deliberately hard for *any* reader, including the verifier. So:

1. The **gate** runs on the **clean twin**: same geometry, maximum-contrast palette, no clutter, no gridlines.
2. The **degraded image** the model actually sees is verified separately with the tolerant reader (`degraded_agree`).
3. A level is tagged **`TASK-LIMITED`** when its degraded agreement is below 95% or its median top-two pixel margin falls under the 0.75% gate. A task-limited level means "the verifier could not read this image", which is a statement about the task, not about the model.

<p align="center">
  <img src="../assets/clean-twin.png" alt="Cluttered image and its clean twin" width="80%">
</p>

## Quality gates

```mermaid
flowchart LR
    M["metrics from verification.jsonl"] --> A{"overall agreement ≥ 99%?"}
    A -->|no| FAIL["gate failed: exit code 1<br/>DB-E101"]
    A -->|yes| B{"overall rejection ≤ 15%?"}
    B -->|no| FAIL
    B -->|yes| C{"every knob level:<br/>agreement ≥ 99% and rejection ≤ 15%?"}
    C -->|no| FAIL
    C -->|yes| PASS["gates pass"]
```

The per-level check exists so that **one bad knob level cannot hide inside a good average**. Agreement is computed over *answered* tasks (not dropped); the stricter **intention-to-treat** agreement (agreeing tasks over all generated) is reported next to it.

## Fault injection: proving the verifier can fail

`render()` has two test-only arguments, `fault_tick_shift_px` and `fault_sidecar_shift_px`, that move the drawn tick marks and/or the sidecar's tick rows.

| Fault | Expected result | Caught by |
|---|---|---|
| Ticks and sidecar both shifted +3 or -3 px (renderer and sidecar share the bug) | rejected | pixel-only baseline check |
| Sidecar alone shifted 4 px | rejected | tick cross-check |
| Heavy clutter (25 and 60 lines) | gate unaffected (clean twin); degraded read counted as a failure; level tagged task-limited | `test_unreadable_clutter_is_counted_against_readability_and_tags_the_level` |
| Malformed or tiny images | no exception, rejected | `test_verifier_never_raises_on_malformed_images` |

A downward tick shift initially slipped through. It was fixed by requiring the lowest tick to sit on the bottom spine detected in the pixels and bars to end on it; both directions are now tested ([VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md) section 6, item 1).

## What the verifier does not guarantee

- It trusts the sidecar's **bar boxes and colors** (the pixel-only check covers the axis and baseline, not each bar's position).
- It certifies that the *chart can be read to the stated answer*, not that a given model *should* read it correctly.
- At extreme clutter (25+ lines, far above the planned 6) the degraded reading can be about one unit off. This is counted against readability and tags the level; it is not a silent pass. An earlier claim that the verifier "fails closed" was withdrawn after a test showed this.

Related: [ADR-0002](../decisions/0002-independent-pixel-verifier.md), [ADR-0003](../decisions/0003-clean-twin-rule.md), [testing and mutation testing](../development/testing.md).

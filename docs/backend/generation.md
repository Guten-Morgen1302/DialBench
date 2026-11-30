# Generation: spec, questions, renderer, colors

How a seed becomes a chart, a question and an exact answer. Files: `spec.py`, `questions.py`, `knobs.py`, `color.py`, `render.py`.

```mermaid
flowchart LR
    seed["base seed"] --> ds["derive_seed(seed, field)"]
    ds --> spec["SceneSpec<br/>family, labels, values, seed, style"]
    spec --> q["build_question / make_question<br/>exact answer"]
    spec --> r["render(spec)"]
    r --> png["PNG 800 x 600"]
    r --> sc["sidecar<br/>ticks, bars"]
    spec -.->|clean=True| twin["clean twin<br/>same geometry"]
```

## Seeds and the spec

`derive_seed(base, field)` hashes `"{base}:{field}"` with SHA-256 and uses the first 8 bytes. Each random field of a scene (`n`, `labels`, `values`, `qtype`, `pick`, `perm`, ...) gets its own generator. Consequences:

- Adding a new field never changes the values of existing ones (the test `test_derived_seeds_are_independent_per_field` guards this).
- The same seed always produces the same scene, on any machine.

`SceneSpec` is a frozen dataclass. `canonical_json()` serializes it with sorted keys and compact separators, and `spec_hash()` is the first 16 hex characters of its SHA-256. The `style` tuple holds sorted `(key, value)` pairs so the spec stays hashable and canonical. A test (`test_slice_spec_hash_is_unchanged_by_the_style_extension`) checks that adding styles did not change the Step 1 hashes.

**Slice-suite scenes** (`make_spec`): 3 to 8 bars, labels sampled from a 30-word list (fruits and vegetables), values uniform in 5 to 100 rounded to one decimal. The knob suites build their own values (see [difficulty knobs](../architecture/difficulty-knobs.md)).

## Questions and answers

Answers are computed by pure functions over the spec (`make_question`, `build_question`), before any pixel exists. Every prompt ends with the same instruction to finish with `ANSWER: <label or number>`, which `normalize.parse_answer` reads. `question_for_verifier` removes the `answer` key, so there is one place that guarantees the verifier cannot see it.

## The renderer

`render(spec, clean=False)` returns `(png_bytes, sidecar)` and is deterministic for a given spec and library version.

| Aspect | Choice | Why |
|---|---|---|
| Backend | matplotlib `Agg` (CPU, headless) | Works in Docker and CI without a display |
| Size | 800 x 600 px at 100 dpi | Fixed geometry makes pixel margins comparable across tasks |
| Axes rectangle | `[0.10, 0.12, 0.87, 0.82]` of the figure | Fixed plot area |
| Bars | `antialiased=False`, no edge line | Crisp, exactly colored edges so a bar's top row can be found by color |
| Y ticks | drawn by DialBench as 1-pixel `Line2D` marks, 8 px long, not by matplotlib's tick machinery | Their pixel rows are known exactly and can be shifted for fault injection |
| Axis range | `y_scale`: top = 1.12 x max; zero axis uses a "nice" step (1, 2, 5, 10 x 10^k) near top/5; a truncated axis starts at the largest nice multiple at or below `frac` x the smallest bar | Same rule for rendering and for the deceptive-level maths |
| Labels | x labels rotated 30 degrees above 6 bars, smaller font above 11; the color knob uses a legend instead | Stay readable up to 15 bars |
| Clutter | `n` distractor polylines with markers, deterministic from the base seed, over the bars; gridlines when requested | The knob itself |
| Palette | 15 fixed colors; `color_similarity` supplies its own | Distinct bars by default |

### The sidecar

Alongside the PNG, `render` records what a verifier needs without reading the spec: image size, the axis (`ticks` with their `value` and pixel row `y_px`, plus a `truncated` flag) and every bar's `x0`, `x1` and color. Bar *tops* are deliberately not recorded; the verifier must find them in the image.

### Clean twin

`render(spec, clean=True)` keeps the geometry but uses the maximum-contrast palette and removes clutter and gridlines. It exists so that the verifier can gate appearance-only knobs on a readable image (see [verification design](../architecture/verification-design.md)).

### Fault arguments

`fault_tick_shift_px` moves the drawn tick marks; `fault_sidecar_shift_px` moves the tick rows recorded in the sidecar. They are used only by the fault-injection tests, never by `generate`.

## Colors

`color.py` is self-contained maths: sRGB to linear to XYZ (D65) to Lab, `delta_e2000` (the full CIEDE2000 formula with the rotation term), and `similar_palette(n, delta)`:

```mermaid
flowchart TD
    A["start at hue 20, L=62, C=40"] --> B["for each next color:<br/>bisect the hue step (50 iterations)"]
    B --> C["realized distance =<br/>CIEDE2000(previous, candidate)<br/>after sRGB clipping and rounding"]
    C --> D{"≥ target delta?"}
    D -->|no| B
    D -->|yes| E["accept color, continue the chain"]
```

Targeting the **realized** distance (not the ideal Lab distance) was a fix: an early version missed its target because of gamut clipping ([VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md) section 6, item 2). `adjacent_delta_es` measures any palette so the task can store `realized_delta_e`.

Related: [pipeline](pipeline.md), [file formats](../api/file-formats.md).

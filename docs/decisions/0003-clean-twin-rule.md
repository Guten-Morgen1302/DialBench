# ADR-0003: The clean-twin rule for appearance-only knobs

**Status:** Accepted

## Context

For `color_similarity` and `clutter` the image the model sees is *deliberately* hard: near-identical colors, lines crossing the bars. A strict pixel reader cannot reliably verify such an image, yet the benchmark needs a trustworthy answer for it.

## Decision

For appearance-only knobs, render a **clean twin**: same geometry, maximum-contrast palette, no clutter, no gridlines. The quality **gate** runs on the twin (the answer is a property of the data and geometry, which are identical). The image the model actually sees is checked **separately** with a tolerant reader and reported as `degraded_agreement`. A level is tagged **`TASK-LIMITED`** when its degraded agreement is below 95% or its median top-two pixel margin is below the 0.75% gate.

## Consequences

- The gate stays meaningful and strict, and the difficulty is not diluted to make verification easy.
- A model failing at a task-limited level cannot be blamed for it: the tag says the verifier itself cannot read that image reliably.
- Honest limit: at extreme clutter (25 and 60 lines, far above the planned maximum of 6) the degraded reader can be about one unit off. An earlier claim that the verifier "fails closed" was **withdrawn** after a test showed this; wrong or missing degraded reads now count against readability and tag the level.
- Cost: one extra render and one extra verification per appearance-only task.

## Evidence

- `dialbench/pipeline.py` (`APPEARANCE_ONLY`, `verify_all`, `level_stats`), `dialbench/render.py` (`clean=True`).
- `tests/test_knobs.py`: `test_clean_twin_keeps_the_geometry_but_not_the_decoration`, `test_clutter_needs_the_clean_twin_and_the_degraded_check_reads_the_shown_image`, `test_unreadable_clutter_is_counted_against_readability_and_tags_the_level`.
- `tests/test_knob_pipeline.py`: `test_task_limited_when_degraded_agreement_is_under_95_percent`, `test_task_limited_when_the_median_margin_is_under_the_gate`.
- Real sweep: degraded agreement is 100% at every level of every knob; no level is task-limited.

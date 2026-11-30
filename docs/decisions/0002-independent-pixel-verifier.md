# ADR-0002: An independent pixel verifier that can fail

**Status:** Accepted

## Context

Truth comes from the spec ([ADR-0001](0001-truth-before-pixels.md)), but a model reads the *image*. We need evidence that the image actually shows the answer, and we must be able to trust that evidence: a verifier that cannot fail proves nothing.

## Decision

Build a verifier that **re-derives each answer from the PNG** using axis calibration, and that **never receives the answer or the values**. It also performs a **pixel-only cross-check** of the axis ticks and the bar baseline, so a bug shared by the renderer and its sidecar is detected. Keep a task only if the verifier agrees with the spec. Gates: agreement at least 99%, rejection at most 15%, overall and at every knob level.

Deceptive tasks are verified through the axis calibration (recovered *data* values), never through bar-height ratios.

## Consequences

- Rendering bugs cannot silently pass: shifted ticks, floating bars and missing axes are rejected.
- The verifier is **not fully independent of the renderer**: it uses the sidecar's bar boxes and colors and the tick positions as hints. This is stated in the README and the technical explanation, and the pixel-only axis and baseline check is the mitigation.
- Verification quality is itself measured, not assumed: fault-injection tests and a mutation check (below).
- Cost: tolerances (2% / 0.5% of span for values, 5% for ratios) and the ambiguity margin (0.75% of image height) are design parameters that need to be defended.

## Evidence

- `dialbench/verify.py`; details in [verification design](../architecture/verification-design.md).
- Fault injection: `test_fault_both_renderer_and_sidecar_shifted_is_caught_by_the_pixel_only_check`, `test_fault_sidecar_only_shift_is_caught` and the knob and deceptive variants.
- **Mutation testing: 12 of 12 mutants killed** (`validation/mutation_results.json`). The first run killed 9 of 12; the three survivors exposed real test gaps (floating bars, ratio tolerance, strict vs tolerant bar reading) which were fixed with new tests in `tests/test_verifier_gaps.py`. The set is hand-picked, not an exhaustive mutation score.
- The first tick-shift fault missed one direction; fixed by requiring the lowest tick and bars to sit on the detected bottom spine ([VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md) section 6).

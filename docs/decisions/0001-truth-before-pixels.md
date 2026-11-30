# ADR-0001: Truth before pixels

**Status:** Accepted

## Context

A benchmark is only as good as its answer key. If answers were read back from the rendered image, a renderer bug (a shifted axis, a clipped bar) would silently become "ground truth", and every model would be scored against it.

## Decision

Generate the **scene spec** (labels, values, style) from a seed first, compute the question and its exact answer from the spec with pure functions, and only then render pixels. The answer exists before any image does.

## Consequences

- Answers are exact by construction (`questions.py`), including the ratio answers of the deceptive family.
- The image is the thing under test, and the **verifier becomes a second opinion** rather than the source of truth ([ADR-0002](0002-independent-pixel-verifier.md)). A task is kept only if both agree.
- The renderer must be deterministic and its geometry known, which is why it records a sidecar.
- Cost: the spec-to-image mapping is now a correctness-critical component, so it is covered by determinism and invariant tests.

## Evidence

- `dialbench/spec.py`, `dialbench/questions.py` (answers are pure functions of the spec).
- `tests/test_spec_questions.py`: `test_question_answers_match_the_spec_and_cover_all_types`, `test_verifier_view_has_no_answer`.
- `tests/test_pipeline.py`: `test_drops_never_change_the_spec_answer`.
- Mutation 12 (ground truth for "highest" computed as "lowest") is killed.

# ADR-0004: Paired, single-knob design

**Status:** Accepted

## Context

If a model does worse on "harder" charts that differ from the easy ones in many ways at once, we cannot say *what* made them harder. We also want to compare levels on the very same chart so that differences in chart content do not masquerade as differences in difficulty.

## Decision

Define each knob so that **every level of a base shares the question and the answer of its level-0 task and differs only in that knob**. Enforce it with explicit invariants in the generators (shared bars keep their values; only the second-largest bar is rescaled for the value gap; appearance and axis knobs leave the data untouched) and with tests. Analyze results as **paired** comparisons between level L and level 0 on the same base.

## Consequences

- A change in accuracy can be attributed to the knob.
- Paired tests use the same charts on both sides, which is more sensitive than comparing unrelated sets ([ADR-0005](0005-exact-mcnemar-holm.md)).
- Generators carry constraints (extra bars stay below the existing second-largest; other values stay below 55% of the top value) so that answers never flip between levels.
- Limit: knobs are varied **one at a time**. Interactions between knobs (for example clutter combined with a small gap) are not measured.

## Evidence

- `dialbench/knobs.py` module docstring (pair invariants), `make_task`.
- `tests/test_knobs.py`: `test_every_level_of_a_base_shares_the_question_and_the_answer`, `test_category_count_keeps_base_categories_and_adds_only_smaller_values`, `test_value_gap_changes_only_the_second_largest_and_keeps_the_order`, `test_data_are_untouched_by_appearance_and_axis_knobs`.
- `tests/test_deceptive.py`: `test_every_level_shares_data_question_and_answer_and_only_the_axis_changes`.
- Every pair is usable in the sweep: 30 of 30 at every level ([VALIDATION_EVIDENCE.md](../../VALIDATION_EVIDENCE.md) section 2).

# ADR-0005: Exact McNemar, Holm correction, and "not testable at this n"

**Status:** Accepted

## Context

With 30 paired bases per knob level, counts are small, many cells are all-correct, and we test many cells at once. A normal-approximation test would be inappropriate, uncorrected multiple testing would manufacture false findings, and silence about low power would be misleading.

## Decision

- Use the **exact two-sided McNemar test** on the discordant pairs of each (knob, level) versus level 0.
- Apply **Holm's step-down correction across every testable cell of a model**.
- Label a cell **"not testable at this n"** when it has fewer than 6 discordant pairs, because with 5 the smallest possible two-sided exact p is 0.0625 and significance is impossible. Never report such a cell as "no effect".
- Score only `correct` and `wrong`; transport failures, truncated and unparseable replies are excluded and counted separately.

## Consequences

- Findings are conservative: in the real sweep only one cell survives correction (clutter, level 2: -33.3 points, Holm p = 0.0078). Clutter levels 1 and 3 have raw p of 0.0215 and 0.0391 but are not significant after Holm.
- Most cells read "not testable at this n". That is the intended honest behavior, and the report states that "no significant change" is not "no change".
- Cost: moderate effects can go undetected at n = 30; the report says so. More bases per knob would be the remedy.

## Evidence

- `dialbench/analyze.py` (`mcnemar_exact`, `holm`, `MIN_DISCORDANT`, `NOT_TESTABLE`).
- `tests/test_analyze.py`: `test_mcnemar_exact_matches_hand_computed_values`, `test_holm_is_monotone_capped_and_matches_a_worked_example`, `test_cells_with_too_few_discordant_pairs_are_labelled_not_testable_and_stay_out_of_holm`, `test_unscored_replies_are_excluded_from_pairs_not_counted_wrong`.
- Worked example with the real data: [statistics](../architecture/statistics.md).

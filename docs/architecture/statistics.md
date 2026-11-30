# Statistics

How DialBench decides that a model got *worse* at a harder level, and when it refuses to decide. Implementation: [`dialbench/analyze.py`](../../dialbench/analyze.py).

## The design

Every level of a base shares its data and question with level 0. So each base gives a **pair** (level 0, level L) of right/wrong outcomes for the same chart. A paired test on those pairs is more sensitive and more honest than comparing two unrelated accuracy numbers.

```mermaid
flowchart TD
    R["Per (knob, level, base) verdict<br/>correct, wrong or other"] --> S["Keep only correct and wrong<br/>(failed, truncated, unparseable are excluded and counted)"]
    S --> P["For each level L > 0, pair with level 0 on the same base"]
    P --> BC["b = level 0 right and level L wrong<br/>c = level 0 wrong and level L right<br/>(the discordant pairs)"]
    BC --> T{"b + c ≥ 6?"}
    T -->|no| NT["status: not testable at this n"]
    T -->|yes| MC["exact two-sided McNemar p"]
    MC --> H["Holm correction across all testable cells of one model"]
    H --> D{"Holm p < 0.05?"}
    D -->|yes, accuracy lower| SD["significant drop"]
    D -->|yes, accuracy higher| SG["significant gain"]
    D -->|no| NS["no significant change"]
```

## Exact McNemar test

With `n = b + c` discordant pairs and no true effect, `b` follows a Binomial(n, 0.5). The two-sided exact p-value is

```text
p = min(1, 2 x P(X <= min(b, c)))      X ~ Binomial(n, 0.5)
```

computed with exact binomial coefficients (`math.comb`), not a chi-square approximation, because the counts are small.

## Holm correction

All testable cells of one model (every knob level that cleared the discordant-pair threshold) are tested together. Holm's step-down method sorts the p-values, multiplies the smallest by `m`, the next by `m - 1`, and so on, and enforces monotonicity (`running = max(running, adjusted)`), capping at 1. It controls the family-wise error rate without assuming independence, and is less conservative than Bonferroni.

## "Not testable at this n"

`MIN_DISCORDANT = 6`. With only 5 discordant pairs, even a perfectly one-sided result (5 versus 0) has an exact two-sided p of `2 x (1/32) = 0.0625`, above 0.05. So a cell with fewer than 6 discordant pairs **cannot** reach significance at any outcome. DialBench labels it **"not testable at this n"** instead of "no effect". The two statements are very different: the first says the sample was too small to tell; the second would claim the model is unaffected.

## Worked example: clutter, level 2 (real data)

From `examples/report.html` (30 bases per level, Gemini):

| Cell (vs level 0) | worse / better (b / c) | exact p | Holm p |
|---|---|---|---|
| clutter L1 | 9 / 1 | 0.0215 | 0.0645 |
| **clutter L2** | **10 / 0** | **0.0020** | **0.0078** |
| clutter L3 | 8 / 1 | 0.0391 | 0.0781 |
| clutter L4 | 6 / 1 | 0.1250 | 0.1250 |

- For L2: `n = 10`, `P(X <= 0) = 1/1024`, so `p = 2/1024 = 0.00195`, shown as 0.0020.
- There are **4 testable cells** (all clutter levels; every other cell had fewer than 6 discordant pairs). Sorted p-values are 0.0020, 0.0215, 0.0391, 0.1250. Holm: `0.00195 x 4 = 0.0078`; then `max(0.0078, 0.0215 x 3 = 0.0645) = 0.0645`; then `max(0.0645, 0.0391 x 2 = 0.0781) = 0.0781`; then `max(0.0781, 0.1250 x 1) = 0.1250`.
- Only L2 stays below 0.05 after correction: **-33.3 points, Holm p = 0.0078**. L1 and L3 look significant on raw p (0.0215, 0.0391) but are not after Holm. L4 is not significant either, and the curve is not monotone, so clutter is a **real weakness but not a clean ramp**.

## Accounting for excluded outcomes

Only `correct` and `wrong` are scored. `unparseable`, `truncated`, `empty_reply` and `failed_call` are excluded from a cell and counted in its `excluded` field, so a transport problem is never read as a perception error. A pair is used only if **both** members are scored.

## What the analysis cannot tell you

- **30 bases per knob** gives limited power: moderate effects can go undetected, and "no significant change" is not "no change".
- **One call per task at temperature 0**: there is no repeat variance, so run-to-run noise is not estimated.
- **Bases are treated as independent**; they are drawn from different seeds but share one generator and one palette.
- **The mock model is synthetic.** Its cells are drawn from assumed accuracies; they are shown in the report as a labelled reference and are excluded from findings.

## The deceptive headline

`headline()` summarizes the deceptive family: it averages the accuracy of the two truncated levels (weighted by pairs) and compares it with the honest level. If a truncated level is significantly worse, it reports the gap in points; otherwise it reports "no significant honest-vs-deceptive gap" with the honest and deceptive accuracies and the number of pairs.

Related: [ADR-0005](../decisions/0005-exact-mcnemar-holm.md), [the report](../frontend/report.md).

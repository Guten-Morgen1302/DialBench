# Architecture decision records

Each record states the context, the decision, its consequences (including the costs) and where the evidence lives in the repository. They record decisions that are visible in the code and in `TECHNICAL_EXPLANATION.md` / `VALIDATION_EVIDENCE.md`; where a record mentions what was tried first, it comes from the documented defect log.

| # | Decision | One line |
|---|---|---|
| [0001](0001-truth-before-pixels.md) | Truth before pixels | Answers come from the seeded spec, never from reading the image |
| [0002](0002-independent-pixel-verifier.md) | Independent pixel verifier | A second opinion that never sees the answer, with fault cross-checks |
| [0003](0003-clean-twin-rule.md) | Clean-twin rule | Gate appearance-only knobs on a clean twin; check the degraded image separately |
| [0004](0004-paired-single-knob-design.md) | Paired, single-knob design | Levels share data and question; only one knob moves |
| [0005](0005-exact-mcnemar-holm.md) | Exact McNemar + Holm | And say "not testable at this n" instead of "no effect" |
| [0006](0006-seeded-reproducibility-manifest.md) | Seeded reproducibility and manifest hash | Per-field derived seeds; `repro` regenerates and compares |
| [0007](0007-offline-single-file-report.md) | Offline single-file report | No scripts, no network, images inlined |
| [0008](0008-sqlite-cache-and-spend-reservation.md) | SQLite cache and spend reservation | Never pay twice, never overshoot the cap |
| [0009](0009-plain-rest-gemini-adapter.md) | Plain REST Gemini adapter | `httpx`, header auth, scrubbed errors, no SDK |
| [0010](0010-docker-judge-image-mock-model.md) | Docker judge image with the mock model | Reproduce everything offline in one command |
| [0011](0011-bar-charts-only-scope.md) | Bar charts only | Depth and verifiability before breadth |

## Template

```text
Status    Accepted
Context   The problem and the constraints
Decision  What we do
Consequences  Benefits, costs and limits
Evidence  Code, tests and logs in this repository
```

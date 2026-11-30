# Contributing

Conventions and recipes for extending DialBench. The guiding rule: **never add a claim that a test or a verifier does not back.**

## Conventions

- **Determinism first.** Any randomness uses `random.Random(derive_seed(seed, "<field>"))` with a new, unique field name. Never use the global `random` state or the clock.
- **Do not change existing seeds or hashes** without saying so. The slice, knob and deceptive manifests (`6eb3940ee1eff4d1`, `14588f9a52955d30`, `75e0b4289e77b5f0`) are checked by `repro`; a change that alters them must be deliberate and documented.
- **Truth before pixels.** Compute answers from the spec; the verifier must never receive them ([ADR-0001](../decisions/0001-truth-before-pixels.md)).
- **Error handling.** CLI failures use `_fail(code, what, fix)` with a stable `DB-Exxx` code; provider failures use the typed exceptions in `providers.py`.
- **Style.** Module docstring first, `from __future__ import annotations`, small functions, type hints; match the surrounding file.
- **Tests with every change**; run the whole suite before you push. A new check in the verifier should come with a fault-injection or mutation case.
- **Secrets.** Never commit `.env`. Never print a key; use `env.scrub` for anything derived from a response.

## Recipe: add a difficulty knob

```mermaid
flowchart TD
    A["1. Add levels to LEVELS and append the name to the END of KNOBS in knobs.py"] --> B["2. Set an explicit SEED_INDEX entry that is not taken (deception is 5, so use 6)"]
    B --> C["3. Implement its branch in make_task:<br/>data untouched, or a documented invariant"]
    C --> D{"appearance-only?"}
    D -->|yes| E["4a. Add to APPEARANCE_ONLY (clean twin + degraded check)"]
    D -->|no| F["4b. Make sure the verifier reads the shown image"]
    E --> G["5. Support the style in render.py"]
    F --> G
    G --> H["6. Add it to ORDER in report.py and to mock.p_for_task"]
    H --> I["7. Tests: shared question and answer, invariant, gates, repro"]
```

`SEED_INDEX` is built from the **position** of each name in `KNOBS`, and `deception` is hard-coded to 5. Reordering `KNOBS` or letting a new knob land on an index that is already used would change the seeds (and therefore the tasks) of existing knobs. Always append, and give the new knob its own explicit index.

Adding a knob **changes the knob suite's manifest** (more tasks), so regenerate `examples/` and update the numbers in the docs. If you want the old manifest to stay valid, add it as its own suite like the deceptive family (`DECEPTIVE`, `generate_knobs(..., suite=...)`).

## Recipe: add a question type

1. Add the branch to `questions.build_question` (and `make_question` if the slice suite should use it).
2. Teach `verify.verify_task` how to answer it from pixels, and `verify.agrees` how to compare.
3. Teach `normalize.score` how to parse and score it.
4. Add fault-injection and mutation-style tests: a question type with no verifier is not allowed to reach models.

## Recipe: add a model provider

See [provider adapter](../api/provider-adapter.md#adding-a-provider-what-you-must-touch).

## Recipe: add a chart family

This is a large change: it needs its own renderer geometry, sidecar, verifier, invariants and tests ([ADR-0011](../decisions/0011-bar-charts-only-scope.md); candidate families are listed in [`TODOS.md`](../../TODOS.md)).

## Before you open a pull request

- [ ] `python -m pytest` passes.
- [ ] `python -m dialbench repro --out <suite>` still reproduces (or the manifest change is intended and explained).
- [ ] If you touched `verify.py`, run `python scripts/mutation_check.py` and confirm all mutants are still killed.
- [ ] Docs updated, including numbers that moved. The [documentation audit](../DOCUMENTATION_AUDIT.md) lists the claims that depend on the code.

Related: [setup](setup.md), [testing](testing.md).

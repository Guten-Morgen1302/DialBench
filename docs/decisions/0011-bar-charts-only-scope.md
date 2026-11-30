# ADR-0011: Bar charts only (for now)

**Status:** Accepted

## Context

Each chart family needs its own renderer geometry, its own verifier (how to recover values from pixels), its own invariants and its own tests. The hackathon window is short and the central claim is *trustworthy answers with a controlled difficulty dial*.

## Decision

Build **one chart family completely**: bar charts, four question types (highest, read a value, compare two, ratio), five knobs and a deceptive family, with a verifier that has been attacked by fault injection and mutation testing. Defer other families.

## Consequences

- Depth over breadth: every claim in the README is backed by a verifier and tests.
- The benchmark says nothing about line charts, pie charts, log or dual axes, scatter plots or grouped bars, and it has no resolution knob.
- Deferred items are recorded in [`TODOS.md`](../../TODOS.md): scatter-count and grouped-bar families (each needs its own verifier), a perceptual-hash distance report, a human baseline panel of 50 hand-answered tasks, a hosted web demo, a two-prompt ablation on one knob, and running on a user's own `tasks.jsonl`.
- Other limits stated in the README stand: 30 bases per knob, one call per task at temperature 0, one evaluated model.

## Evidence

- `dialbench/spec.py` (`family` is `bar` or `deceptive_bar`), `dialbench/render.py` (bar renderer only).
- `README.md` "Known limits", `TECHNICAL_EXPLANATION.md` "Assumptions and limits", `TODOS.md`.

# TODOS

Deferred items from the /autoplan review of the DialBench design (2026-11-30). Plan: `~/.gstack/projects/InnodataAIHackathon/harsh-unknown-design-20261130-132454.md`.

## Deferred scope
- **Scatter-count and grouped-bar families.** Why: widen coverage after the four core families work. Cons: each needs its own verifier. Context: only after the pixel verifier is stable for bar. Priority P3. Depends on: step 4 of the plan.
- **Perceptual-hash distance report.** Why: proves images differ, not just seeds. Cons: extra dependency and report space. Context: variation evidence already has spec-hash coverage. Priority P3.
- **Human baseline panel (50 hand-answered tasks).** Why: gives a human ceiling for hard levels. Cons: author labor. Context: the per-level pixel margin covers the cheap version first. Priority P2. Depends on: a first real report.
- **Hosted web demo.** Why: easier sharing. Cons: hosting and keys. Context: the static report plus `examples/` already shares offline. Priority P3.
- **Two-prompt ablation on one knob.** Why: shows thresholds are not prompt artifacts. Cons: doubles calls for that knob. Context: needs the price pilot first. Priority P2.
- **Run on a user's own `tasks.jsonl`.** Why: the benchmark-builder use case. Cons: widens the input contract. Context: `export` defines the file format first. Priority P2. Depends on: `export`.
- **`dialbench cache clear`, `--no-fonts`.** Why: small conveniences. Priority P3.
- **DESIGN.md or a `/design-consultation` pass for the report.** Why: align tokens once a first report exists. Priority P3.

## Review follow-ups
- Run `/design-review` on the rendered report after it exists (visual QA).
- Run `/devex-review` after implementation to measure the real time to a rendered report against the under-5-minutes target.

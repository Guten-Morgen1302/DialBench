# DialBench: technical explanation

Track 2 (Visual Problem & Model Evaluation). Image family: synthetic bar charts. Visual problem: **at what point does a
vision model stop reading a chart correctly, and does a misleading axis fool it?** Practical impact: people pick and audit
vision models for chart reading (dashboards, reports, document extraction) and need a test whose answers are trustworthy
and whose difficulty is a controlled dial, not a pile of unrelated images.

## Pipeline

```
seed -> SceneSpec (labels, values, style) -> question + exact answer   (truth exists before any pixel)
     -> deterministic renderer (matplotlib Agg) -> PNG + sidecar (axis ticks, bar boxes)
     -> pixel verifier re-derives the answer from the image alone -> keep only tasks where it agrees
     -> model runner (mock | Gemini, cached, spend-capped) -> paired analysis -> offline HTML report
```

| Module | Role |
|---|---|
| `spec.py`, `questions.py` | seeded scene and question; per-field derived seeds so adding a field never reshuffles others |
| `knobs.py` | five knobs, paired bases, deceptive family |
| `render.py` | deterministic chart renderer + sidecar |
| `verify.py` | independent pixel verifier with fault cross-checks |
| `pipeline.py` | generate / verify / gates / manifest / repro (process pool for generation) |
| `providers.py`, `cache.py`, `runner.py` | Gemini REST adapter, SQLite cache, bounded-concurrency runner with a spend cap |
| `analyze.py`, `report.py` | exact McNemar + Holm, single-file offline report |

## Design decisions

1. **Truth before pixels.** Answers come from the spec, never from reading the image. The verifier then re-derives them
   from pixels. A task is kept only if both agree, so a renderer bug cannot silently produce a wrong "ground truth".
2. **A verifier that can fail.** It recovers values by axis calibration (lowest and highest tick), and cross-checks the
   drawn ticks and bar bottoms against the spine and baseline it detects in the pixels. Shifting the ticks, or only the
   sidecar, is caught (fault-injection tests, both directions).
3. **Clean-twin rule.** For appearance-only knobs (color similarity, clutter) the answer is verified on a clean twin with
   the same geometry; the degraded image the model actually sees is checked separately with a tolerant reader. A level is
   tagged `TASK-LIMITED` if that reading fails (agreement under 95%) or the top-two pixel margin is under 0.75% of the height.
4. **One dial at a time, paired.** Every level of a base shares the question and answer with level 0 and differs only in
   the knob (invariants are tested). The analysis is then a paired comparison on the same chart.
5. **Honest statistics.** Exact McNemar on discordant pairs, Holm correction across all testable cells; cells with fewer
   than 6 discordant pairs are labelled "not testable at this n" instead of reported as "no effect".
6. **Cost and reproducibility.** Requests are cached by a hash of prompt, image and model; spend is reserved before dispatch
   (the first call runs alone to learn the real cost, then up to N calls run concurrently with reservations held); a hard
   cap stops the run (exit code 3). A manifest hash makes any suite reproducible from seeds (`repro`).

## Task variation strategy

- Question types: highest bar, read a value, compare two bars, and a ratio ("how many times larger").
- Knobs (levels): number of bars (3 to 15), gap between the top two (40% to 4%), color similarity (adjacent bars 40 to 5
  CIEDE2000 apart), clutter (0 to 6 distractor lines plus gridlines), axis mode (zero or truncated).
- Deceptive family: the same data and the same question on an honest axis and on two truncated axes. The picture
  overstates the ratio (at least 1.2x and 1.6x on every base), the answer never changes. The report records whether a
  wrong answer matches the misleading picture.
- Suites: slice (200, Step 1 regression), knobs (660), deceptive (90). 750 tasks across the two sweeps.

## Assumptions and limits (stated, not hidden)

- The verifier uses sidecar position hints (bar boxes, tick positions), so it is not independent of the renderer; the
  pixel-only axis and baseline cross-check guards against a shared bug.
- Bar charts only. Line, pie, log axis, dual axis and the resolution knob are not built.
- 30 paired bases per knob: moderate effects can go undetected. One call per task at temperature 0 (no repeat variance).
- Dollar figures use an owner-supplied price table ($0.75 / $3.75 per million input / output tokens through 2026-12-31),
  which I could not verify independently.
- The mock model is a deterministic synthetic curve for offline runs; it is labelled as such everywhere and is not evidence
  about any real model.
- Extreme clutter (25+ lines, far beyond the planned 6) can make the degraded reading slightly wrong; that is counted as
  a readability failure, not a silent pass.

## Models, tools and reuse (full disclosure)

- **Evaluated model:** `gemini-3.8-flash` via the Gemini REST API (header auth; key in `.env`, never committed).
  Baseline reference: the in-repo `mock` model.
- **Built with:** Claude Code (Claude Sonnet 5.5) wrote the code and tests in an interactive session with the author, who
  directed scope and approved decisions. Planning used the gstack skills `office-hours` and `autoplan`, which ran
  Claude-based review passes. No other coding agent or model was used (an earlier plan to use Codex was replaced by Claude).
- **Libraries reused:** matplotlib (Agg renderer, viridis map), NumPy, Pillow, httpx, Typer, pytest. CIEDE2000 is implemented
  in `color.py` and checked against the published Sharma, Wu and Dalal test pairs.
- **Related work** that motivated the design: ChartQA, PlotQA, CharXiv and misleading-chart collections. The difference
  claimed here is controlled single-knob sweeps with pixel-verified answers, not a larger question set.

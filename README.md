# DialBench

A Visual Task Factory with a difficulty dial (Innodata AI Hackathon, Challenge 02).
DialBench generates synthetic charts from known numbers, re-derives each answer from the
pixels with an independent verifier, and measures where vision models stop reading charts
correctly.

**Status: Steps 1, 1b and 2.** Bar charts, three question types (biggest, read a value, compare two), a pixel
verifier, a mock model, a Gemini adapter with a cache and spend cap, and the difficulty knobs (number of bars,
gap between the top two, color similarity, clutter, axis mode). Later steps add the deceptive family, the
statistics and the HTML report.

## Quickstart

```
pip install matplotlib numpy pillow typer pytest
python -m dialbench generate --scale slice     # 200 tasks into ./dialbench_out/
python -m dialbench verify                     # pixel verifier, prints agreement
python -m dialbench run --model mock           # accuracy table for the mock model
python -m dialbench generate --suite knobs --out out_knobs   # every knob, 30 paired bases (660 tasks, ~5 min)
python -m dialbench verify --out out_knobs     # per-level agreement, degraded-image check, pair counts
python -m dialbench run --model gemini --limit 50 --budget 1 --yes   # real model, key in .env
python -m dialbench repro                      # regenerate and compare the manifest
python -m pytest                               # tests
```

Exit codes: 0 success, 1 a quality gate failed (agreement below 99%, rejection above 15%,
manifest mismatch), 2 usage error.

## Difficulty knobs (Step 2)

| Knob | Levels (easiest to hardest) | Verified how |
|---|---|---|
| number of bars | 3, 5, 8, 11, 15 | the image the model sees |
| gap between the top two | 40%, 25%, 15%, 8%, 4% of the max | the image the model sees |
| color similarity (legend, no axis labels) | adjacent bars 40, 25, 15, 8, 5 CIEDE2000 apart | clean twin, plus a degraded-image check |
| clutter (gridlines + distractor lines) | 0, 1, 2, 4, 6 lines | clean twin, plus a degraded-image check |
| axis mode (category, not ordered) | zero baseline, truncated | the image the model sees |

Every level of a base shares its question and answer with the easiest level and differs only in the knob
(pair invariants are tested). A level is tagged `TASK-LIMITED` when the verifier cannot read the image the
model actually sees (under 95% agreement) or the top-two pixel margin falls under the ambiguity gate.

## Known limits

- The verifier uses position hints from the chart drawer (bar boxes, axis tick positions), so it
  is not fully independent of the renderer. A pixel-only axis and baseline cross-check guards
  against a shared bug.
- Bar charts only. Deceptive charts, line and pie charts, log axes and the resolution knob are not built yet.
- The color-similarity level 40 realizes 28.7 to 40 CIEDE2000 between neighbors (sRGB gamut clipping); other
  levels are within 5% of target.
- The degraded-image check can return a slightly wrong value under extreme clutter (25+ lines, far above the
  planned maximum of 6); that counts as a failure for readability, not as a silent pass.
- The mock model has no network or keys; its accuracy curve is synthetic.
- Real runs need `GEMINI_API_KEY` and `GEMINI_MODEL` in `.env` (see `.env.example`). Dollar figures use
  an owner-supplied price table ($0.75 / $3.75 per million input / output tokens through 2026-12-31, doubling on 2027-01-01).

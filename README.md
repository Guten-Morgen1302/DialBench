# DialBench

A Visual Task Factory with a difficulty dial (Innodata AI Hackathon, Challenge 02).
DialBench generates synthetic charts from known numbers, re-derives each answer from the
pixels with an independent verifier, and measures where vision models stop reading charts
correctly.

**Status: Step 1 + 1b (bar-chart vertical slice and a real-model smoke gate).** Bar charts, three question types
(biggest, read a value, compare two), a pixel verifier and a mock model. Later steps add the
difficulty dials, the deceptive family, real-model runs and the HTML report.

## Quickstart

```
pip install matplotlib numpy pillow typer pytest
python -m dialbench generate --scale slice     # 200 tasks into ./dialbench_out/
python -m dialbench verify                     # pixel verifier, prints agreement
python -m dialbench run --model mock           # accuracy table for the mock model
python -m dialbench run --model gemini --limit 50 --budget 1 --yes   # real model, key in .env
python -m dialbench repro                      # regenerate and compare the manifest
python -m pytest                               # tests
```

Exit codes: 0 success, 1 a quality gate failed (agreement below 99%, rejection above 15%,
manifest mismatch), 2 usage error.

## Known limits (Step 1)

- The verifier uses position hints from the chart drawer (bar boxes, axis tick positions), so it
  is not fully independent of the renderer. A pixel-only axis and baseline cross-check guards
  against a shared bug.
- Only zero-baseline bar charts, no difficulty knobs yet, so agreement on this slice is the
  easiest case for the verifier.
- The mock model has no network or keys; its accuracy curve is synthetic.
- Real runs need `GEMINI_API_KEY` and `GEMINI_MODEL` in `.env` (see `.env.example`). Dollar figures use
  an assumed price table ($1 / $5 per million input / output tokens), not a verified price list.

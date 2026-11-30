# DialBench

A Visual Task Factory with a difficulty dial (Innodata AI Hackathon, Challenge 02).
DialBench generates synthetic charts from known numbers, re-derives each answer from the
pixels with an independent verifier, and measures where vision models stop reading charts
correctly.

**Status: complete for the hackathon submission (Track 2).** Bar charts, four question types, a pixel verifier with
fault cross-checks, five difficulty knobs plus a deceptive-bar family (750 tasks), a mock model, a Gemini adapter with
cache, spend cap and bounded concurrency, exact McNemar + Holm analysis, and a single-file offline HTML report.

## Submission map (five deliverables)

| Deliverable | Where |
|---|---|
| Runnable source code + setup | this README, `Dockerfile`, `scripts/judge_run.sh` |
| Sample outputs | `examples/report.html` (real gemini-3.8-flash sweep), `examples/tasks/` (13 inspectable task packages), `examples/results/` (manifests and per-task logs) |
| Validation evidence | `VALIDATION_EVIDENCE.md`, `validation/pytest_log.txt`, `validation/mutation_results.json` |
| Technical explanation | `TECHNICAL_EXPLANATION.md` (design, assumptions, variation strategy, models and tools used) |
| Walkthrough demo | `DEMO_SCRIPT.md` (2 to 3 minute terminal script) |

## Run it in Docker (judges; no network needed at run time)

```
docker build -t dialbench .
docker run --rm dialbench          # tests, reproducibility of all suites, mock model, offline report
```

The container runs `scripts/judge_run.sh`: `pytest`, then generate, verify and `repro` for the slice, knob and deceptive
suites, the mock model, and `report`. It writes `/tmp/dialbench_judge/report.html`. To read it:
`docker run --rm -v "$PWD/out:/out" -e OUT=/out dialbench` (on Windows Git Bash prefix `MSYS_NO_PATHCONV=1`) and open `out/report.html`. The real-model sweep is not rerun
in Docker (it needs an API key and network); its committed results are in `examples/`.

## Quickstart (local)

```
pip install -e ".[dev]"
python -m dialbench generate --scale slice            # Step 1: 200 tasks into ./dialbench_out/
python -m dialbench verify                            # pixel verifier, prints agreement
python -m dialbench generate --suite knobs --out out_knobs          # 660 tasks, 30 paired bases per knob (~35 s)
python -m dialbench generate --suite deceptive --out out_d          # 90 tasks, honest vs truncated axes
python -m dialbench verify --out out_knobs                          # per-level agreement, degraded check, pairs
python -m dialbench run --model mock --out out_knobs                # offline reference curve
python -m dialbench run --model gemini --out out_knobs --workers 5 --budget 8 --yes   # real model, key in .env
python -m dialbench report out_knobs out_d --out report.html --open # paired McNemar + Holm, offline HTML
python -m dialbench repro --out out_knobs                           # regenerate and compare the manifest
python -m pytest                                                    # 95 tests
python scripts/mutation_check.py                                    # break the verifier on purpose; tests must notice
```

Exit codes: 0 success, 1 a quality gate failed (agreement below 99%, rejection above 15%, manifest mismatch),
2 usage error, 3 partial run (spend cap reached), 4 provider or auth error.

## Real-model results (gemini-3.8-flash, 750 tasks)

Open `examples/report.html`. Short version: the model reads 6 to 15 bars, a 4% top-two gap, near-identical colors, a
truncated axis and deceptive truncated-axis ratio questions at 97 to 100%. **Clutter (gridlines plus distractor lines) is
the one weakness**: accuracy falls from 97% to 63 to 80%, with one level (2 lines) significant after Holm correction
(-33 points, p = 0.0078). Most other cells are "not testable at this n" with 30 bases, which is not evidence of no effect.
Details and the full tables are in `VALIDATION_EVIDENCE.md`.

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
- Bar charts only. Line and pie charts, log axes, dual axes and the resolution knob are not built.
- The color-similarity level 40 realizes 28.7 to 40 CIEDE2000 between neighbors (sRGB gamut clipping); other
  levels are within 5% of target.
- The degraded-image check can return a slightly wrong value under extreme clutter (25+ lines, far above the
  planned maximum of 6); that counts as a failure for readability, not as a silent pass.
- The mock model has no network or keys; its accuracy curve is synthetic.
- Real runs need `GEMINI_API_KEY` and `GEMINI_MODEL` in `.env` (see `.env.example`). Dollar figures use
  an owner-supplied price table ($0.75 / $3.75 per million input / output tokens through 2026-12-31, doubling on 2027-01-01).

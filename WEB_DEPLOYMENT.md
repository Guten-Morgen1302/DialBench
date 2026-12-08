# DialBench web app (Vercel)

Public site: https://dialbench.vercel.app

## Architecture
- `app.py` exposes the FastAPI app from `dialbench_web/api.py` (one Vercel Python Function).
- `dialbench_web/service.py` and `dialbench_web/trace.py` call the existing engine (`dialbench.knobs`, `render`, `verify`, `normalize`, `analyze`). No algorithm is reimplemented; the trace reports the engine's own return values and measured wall-clock durations.
- Stateless: a task is rebuilt from an HMAC-signed token holding `(knob, level, seed, qtype)`. The token never contains the answer.
- `public/` is the built Vite + React + TypeScript frontend (source in `web/`), served by the Vercel CDN. Rebuild: `cd web && npm ci && npm run build`.
- `dialbench_web/data/benchmark.json` is the recorded 750-task Gemini run, built by `python scripts/build_web_data.py out_knobs out_d`.

## Streaming
`POST /api/execute/stream` returns NDJSON (`application/x-ndjson`): one event per line (`start`, `log`, `stage`, `artifact`, `done`) with run id, sequence, wall-clock timestamp, module, function, inputs, outputs, duration and status. Incremental delivery was measured on the deployed site (events produced before the render finished arrive before the chart event). Deep Inspection replays a stored trace and is labelled PLAYBACK.

## PDF report (the only public report format)
`POST /api/report/pdf` assembles a PDF with ReportLab (JetBrains Mono and Inter, bundled in `dialbench_web/fonts/`; equations are Matplotlib mathtext rendered at 300 dpi) from the trace events the browser already holds. It never re-runs a task or calls a model, redacts anything that looks like a credential, and accepts gzip bodies up to the 4.4 MB request limit. Benchmark runs keep full evidence (chart image and complete trace) for the first three tasks and for problem tasks (up to twelve) and a compact record for the rest; the PDF says what was retained. An interrupted benchmark exports a PDF labelled PARTIAL. Tests: `tests/test_report_pdf.py`.

## Evaluation modes
| mode | what it is |
|---|---|
| human | you answer; the ground truth and verifier measurements are withheld until you reveal |
| gemini (live) | a real Gemini call for each *verified* task; sends only the image and question text |
| replay | recorded historical Gemini responses for the 750 benchmark tasks (never a substitute for live inference) |
| none | engine and verifier only, no model |

The mock model exists for automated tests only (`DIALBENCH_ENABLE_MOCK=1`); it is not offered on the public site.

## Enabling live Gemini (owner action; not enabled)
Set these **server-side** Vercel environment variables (Production), never in frontend code or git:

| variable | purpose |
|---|---|
| `DIALBENCH_LIVE_GEMINI` | set to `1` to allow live calls |
| `GEMINI_API_KEY` | the provider key |
| `GEMINI_MODEL` | model id to call |
| `DIALBENCH_LIVE_CODE` | optional: when set, visitors must enter it (sent as `X-DialBench-Live-Code`); when unset live is open to everyone |
| `DIALBENCH_LIVE_MAX_PER_HOUR` | optional per-instance cap (default 20) |

Controls: optional access code, a per-instance hourly cap, at most two simultaneous provider calls per instance, one call per request, a cost estimate and confirmation before live benchmarks, and the run stops on the first blocked or failed provider call. **These are not a global spending cap**: Vercel Functions have no shared storage here, so also set a budget/quota on the Google API key. Until the required variables exist, live runs report exactly which are missing.

## Deploy / rollback
```
vercel deploy --prod --yes          # deploy
vercel ls                           # list deployments
vercel rollback <deployment-url>    # roll production back
```

## Local run
```
pip install -e ".[dev]"
python -m uvicorn app:app --port 8000   # serves API and public/
```

## CLI parity check
`python scripts/compare_cli_web.py out_knobs out_d [--url https://dialbench.vercel.app]` replays CLI-generated configurations through the website backend and compares task ids, specifications, questions, ground truth, recovered pixel values, verification decisions and scoring. PNG bytes may differ across platforms and are reported separately.

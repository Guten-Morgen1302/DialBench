# DialBench web app (Vercel)

Public site: https://dialbench.vercel.app

## Architecture
- `app.py` exposes the FastAPI app from `dialbench_web/api.py` (one Vercel Python Function).
- `dialbench_web/service.py` only wraps the existing engine (`dialbench.knobs`, `render`, `verify`, `normalize`, `mock`, `analyze`). No algorithm is reimplemented.
- State is stateless: a task is rebuilt from an HMAC-signed token holding `(knob, level, seed, qtype)`. The token never contains the answer.
- `public/` is the built Vite + React + TypeScript frontend (source in `web/`), served by the Vercel CDN. Rebuild with `cd web && npm ci && npm run build`.
- `dialbench_web/data/benchmark.json` is the recorded 750-task Gemini run, built by `python scripts/build_web_data.py out_knobs out_d`.

## Model modes
| mode | what it is |
|---|---|
| mock | built-in simulation, always labelled SIMULATED |
| replay | the real recorded Gemini answer, only for the 750 benchmark tasks |
| gemini (live) | **disabled**. Needs `DIALBENCH_LIVE_GEMINI=1` plus server-side key/model env vars, and no global spend cap exists, so it is off |

## Environment variables (Vercel, server-side only)
- `DIALBENCH_SECRET`: signs task tokens (set in Production).
- No Gemini key is configured on Vercel.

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

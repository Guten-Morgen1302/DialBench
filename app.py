"""Vercel entrypoint: the FastAPI app that wraps the DialBench engine. The frontend is served from public/."""

import os
from pathlib import Path

from dialbench_web.api import app  # noqa: F401

# On Vercel, public/ is served by the CDN. Locally (uvicorn app:app) serve it from the app for convenience.
_public = Path(__file__).parent / "public"
if not os.environ.get("VERCEL") and _public.exists():
    from fastapi.staticfiles import StaticFiles

    app.mount("/", StaticFiles(directory=_public, html=True), name="public")

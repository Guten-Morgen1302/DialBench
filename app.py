"""Vercel entrypoint: the FastAPI app that wraps the DialBench engine. The frontend is served from public/."""

from dialbench_web.api import app  # noqa: F401

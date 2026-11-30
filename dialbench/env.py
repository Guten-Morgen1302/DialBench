"""Tiny .env loader and secret scrubbing. Values are never printed or logged."""

from __future__ import annotations

import os
import re
from pathlib import Path

SECRET_NAMES = ("GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "GOOGLE_API_KEY")


def load_dotenv(path: str | Path = ".env") -> list[str]:
    """Load KEY=VALUE lines into os.environ without overriding real environment variables.

    Returns the names loaded (never the values).
    """
    p = Path(path)
    loaded: list[str] = []
    if not p.exists():
        return loaded
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*?)\s*$", line)
        if not m or line.lstrip().startswith("#"):
            continue
        name, value = m.group(1), m.group(2).strip().strip('"').strip("'")
        if name not in os.environ and value:
            os.environ[name] = value
            loaded.append(name)
    return loaded


def secret_values() -> list[str]:
    return [v for n in SECRET_NAMES if (v := os.environ.get(n))]


def scrub(text: str, secrets: list[str] | None = None) -> str:
    """Remove every known secret value (and anything that looks like an API key query parameter)."""
    out = str(text)
    for s in (secrets if secrets is not None else secret_values()):
        if s and len(s) >= 8:
            out = out.replace(s, "***")
    return re.sub(r"(key=)[^&\s'\"]+", r"\1***", out)

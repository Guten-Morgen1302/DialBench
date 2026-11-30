"""SQLite answer cache (WAL, one row per call). Keyed on the final request, so a changed prompt, image,
model, temperature or repeat index never serves a stale answer. Spend is persisted per call."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path


def request_hash(prompt: str, image_png: bytes, model: str) -> str:
    h = hashlib.sha256()
    h.update(json.dumps({"prompt": prompt, "model": model}, sort_keys=True).encode())
    h.update(hashlib.sha256(image_png).digest())
    return h.hexdigest()


def cache_key(req_hash: str, adapter_version: str, temperature: float, max_tokens: int, repeat_index: int) -> str:
    return hashlib.sha256(json.dumps({"req": req_hash, "adapter": adapter_version, "temperature": temperature,
                                      "max_tokens": max_tokens, "repeat": repeat_index}, sort_keys=True).encode()).hexdigest()


class Cache:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), timeout=30)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("""CREATE TABLE IF NOT EXISTS calls (
            key TEXT PRIMARY KEY, model TEXT, repeat_index INTEGER, text TEXT,
            input_tokens INTEGER, output_tokens INTEGER, cost REAL, created REAL)""")
        try:
            self.conn.execute("ALTER TABLE calls ADD COLUMN finish_reason TEXT")
        except sqlite3.OperationalError:
            pass  # column already exists
        self.conn.commit()

    def get(self, key: str):
        row = self.conn.execute("SELECT text, input_tokens, output_tokens, cost, finish_reason FROM calls WHERE key=?", (key,)).fetchone()
        return None if row is None else {"text": row[0], "input_tokens": row[1], "output_tokens": row[2], "cost": row[3],
                                                    "finish_reason": row[4]}

    def put(self, key: str, model: str, repeat_index: int, text: str, input_tokens: int, output_tokens: int, cost: float,
            finish_reason: str | None = None) -> None:
        with self.conn:  # one atomic transaction per call
            self.conn.execute("INSERT OR REPLACE INTO calls (key, model, repeat_index, text, input_tokens, output_tokens, cost, created, finish_reason) "
                              "VALUES (?,?,?,?,?,?,?,?,?)",
                              (key, model, repeat_index, text, input_tokens, output_tokens, cost, time.time(), finish_reason))

    def total_spend(self) -> float:
        return float(self.conn.execute("SELECT COALESCE(SUM(cost),0) FROM calls").fetchone()[0])

    def count(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0])

    def close(self) -> None:
        self.conn.close()

"""
query_cache.py
--------------
SQLite-backed cache for question -> (sql, answer, columns, rows).

- Deterministic keyed by normalized question text + database mtime.
- Returns instantly on repeat questions, saving LLM cost + latency.
- Client-friendly: shows "served from cache" so users know why it's fast.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

CACHE_FILE = Path("logs/query_cache.sqlite")


def _fingerprint(question: str, db_path: str) -> str:
    try:
        mtime = int(os.path.getmtime(db_path))
    except OSError:
        mtime = 0
    key = question.strip().lower() + f"|db={mtime}"
    return hashlib.sha256(key.encode()).hexdigest()


def _conn() -> sqlite3.Connection:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(CACHE_FILE)
    c.execute(
        """
        CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            question TEXT,
            payload TEXT,
            created_at REAL
        )
        """
    )
    return c


def get(question: str, db_path: str) -> Optional[Dict[str, Any]]:
    key = _fingerprint(question, db_path)
    with _conn() as c:
        row = c.execute(
            "SELECT payload FROM cache WHERE key = ?", (key,)
        ).fetchone()
    if not row:
        return None
    try:
        return json.loads(row[0])
    except json.JSONDecodeError:
        return None


def put(question: str, db_path: str, payload: Dict[str, Any]) -> None:
    key = _fingerprint(question, db_path)
    with _conn() as c:
        c.execute(
            "INSERT OR REPLACE INTO cache (key, question, payload, created_at) "
            "VALUES (?, ?, ?, ?)",
            (key, question, json.dumps(payload, default=str), time.time()),
        )


def clear() -> int:
    with _conn() as c:
        n = c.execute("SELECT COUNT(*) FROM cache").fetchone()[0]
        c.execute("DELETE FROM cache")
    return n


def stats() -> Tuple[int, float]:
    with _conn() as c:
        row = c.execute("SELECT COUNT(*), MAX(created_at) FROM cache").fetchone()
    return int(row[0] or 0), float(row[1] or 0.0)

"""
query_logger.py
---------------
Durable JSONL audit log for every question asked, SQL generated, and
guard decision made. Enterprise BI teams need this for compliance —
"prove no one dropped a table via the LLM."

Every line in logs/queries.jsonl is one full turn:

    {
      "run_id": "e0a1c3f2",
      "ts": "2026-07-24T18:03:11.482Z",
      "question": "top 5 products by revenue last month",
      "sql": "SELECT ...",
      "guard": {"ok": true, "reason": "", "matched": []},
      "executed": true,
      "row_count": 5,
      "latency_ms": {"sql_gen": 812, "exec": 4, "insight": 604, "total": 1420},
      "answer": "Pro Plan led with $12,438 ...",
      "error": null
    }
"""

from __future__ import annotations

import json
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


DEFAULT_LOG_FILE = Path("logs/queries.jsonl")


@dataclass
class QueryTrace:
    run_id: str
    ts: str
    question: str
    sql: str = ""
    guard: Dict[str, Any] = field(default_factory=dict)
    executed: bool = False
    row_count: int = 0
    columns: List[str] = field(default_factory=list)
    latency_ms: Dict[str, int] = field(default_factory=dict)
    answer: str = ""
    error: Optional[str] = None


class QueryLogger:
    def __init__(self, log_file: Path = DEFAULT_LOG_FILE) -> None:
        self.log_file = Path(log_file)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def new_trace(self, question: str) -> QueryTrace:
        return QueryTrace(
            run_id=str(uuid.uuid4())[:8],
            ts=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            question=question,
        )

    def write(self, trace: QueryTrace) -> None:
        with self.log_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(trace), ensure_ascii=False) + "\n")

    @contextmanager
    def timer(self, trace: QueryTrace, key: str):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            trace.latency_ms[key] = int((time.perf_counter() - t0) * 1000)


def load_traces(log_file: Path = DEFAULT_LOG_FILE) -> List[Dict[str, Any]]:
    log_file = Path(log_file)
    if not log_file.exists():
        return []
    out: List[Dict[str, Any]] = []
    with log_file.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out

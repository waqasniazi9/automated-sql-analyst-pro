"""
sql_agent.py  (Pro)
-------------------
Text-to-SQL analyst with:

- FK-aware schema introspection (LLM sees relationships, not just columns).
- Conversational memory (follow-up questions carry prior context).
- Confidence self-score (0..1) attached to every answer.
- Suggested follow-up questions after every insight.
- Auto-retry with error feedback if SQL fails at runtime.
- Multi-layer safety guard + read-only SQLite execution.
- Full JSONL audit log + SQLite result cache.

Environment:
    OPENAI_API_KEY   required
    OPENAI_MODEL     optional (default gpt-4o-mini)
    SALES_DB         optional (default sales.db)
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv
from openai import OpenAI

from sql_guard import validate_sql, open_readonly_connection, GuardResult
from query_logger import QueryLogger, QueryTrace
import query_cache


load_dotenv()

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
SALES_DB     = os.getenv("SALES_DB", "sales.db")


# --------------------------------------------------------------------------- #
# Result type
# --------------------------------------------------------------------------- #

@dataclass
class AnalystResult:
    ok: bool
    question: str
    sql: str = ""
    guard: Optional[GuardResult] = None
    columns: List[str] = field(default_factory=list)
    rows: List[Tuple] = field(default_factory=list)
    answer: str = ""
    confidence: float = 0.0                       # 0..1
    followups: List[str] = field(default_factory=list)
    error: Optional[str] = None
    latency_ms: Dict[str, int] = field(default_factory=dict)
    run_id: str = ""
    from_cache: bool = False


# --------------------------------------------------------------------------- #
# Analyst
# --------------------------------------------------------------------------- #

class SQLAnalyst:
    def __init__(
        self,
        db_path: str = SALES_DB,
        model: str = OPENAI_MODEL,
        max_rows: int = 500,
        use_cache: bool = True,
    ) -> None:
        self.db_path = db_path
        self.model = model
        self.max_rows = max_rows
        self.use_cache = use_cache

        if not os.getenv("OPENAI_API_KEY"):
            raise RuntimeError(
                "OPENAI_API_KEY is not set. Add it to .env or environment."
            )
        self.client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
        self.logger = QueryLogger()
        self._schema_cache: Optional[str] = None

        # Conversation state: list of {"q": str, "a": str, "sql": str}
        self.history: List[Dict[str, str]] = []

    # ------------------------------------------------------------------ #
    # Public entry point
    # ------------------------------------------------------------------ #

    def ask(self, question: str) -> AnalystResult:
        trace = self.logger.new_trace(question)

        # 0) Cache check
        if self.use_cache:
            cached = query_cache.get(question, self.db_path)
            if cached:
                return AnalystResult(
                    ok=True,
                    question=question,
                    sql=cached["sql"],
                    columns=cached["columns"],
                    rows=[tuple(r) for r in cached["rows"]],
                    answer=cached["answer"],
                    confidence=cached.get("confidence", 0.85),
                    followups=cached.get("followups", []),
                    latency_ms={"total": 0, "cache": 1},
                    from_cache=True,
                    run_id=trace.run_id,
                )

        # 1) Generate SQL
        try:
            with self.logger.timer(trace, "sql_gen"):
                sql = self._generate_sql(question)
            trace.sql = sql
        except Exception as exc:  # noqa: BLE001
            return self._finalize_error(trace, f"SQL generation failed: {exc}")

        # 2) Guard
        guard = validate_sql(sql)
        trace.guard = {"ok": guard.ok, "reason": guard.reason, "matched": guard.matched}
        if not guard.ok:
            return self._finalize_error(trace, guard.reason, sql=sql, guard=guard)

        # 3) Execute (retry once on SQL error)
        exec_error: Optional[str] = None
        columns: List[str] = []
        rows: List[Tuple] = []
        for attempt in range(2):
            try:
                with self.logger.timer(trace, "exec"):
                    columns, rows = self._execute(sql)
                exec_error = None
                break
            except sqlite3.Error as exc:
                exec_error = str(exc)
                if attempt == 0:
                    sql = self._regenerate_sql(question, sql, exec_error)
                    trace.sql = sql
                    guard = validate_sql(sql)
                    trace.guard = {"ok": guard.ok, "reason": guard.reason, "matched": guard.matched}
                    if not guard.ok:
                        return self._finalize_error(trace, guard.reason, sql=sql, guard=guard)
                    continue
                return self._finalize_error(trace, f"SQL execution failed: {exec_error}", sql=sql)

        trace.executed = True
        trace.row_count = len(rows)
        trace.columns = columns

        # 4) Insight synthesis
        try:
            with self.logger.timer(trace, "insight"):
                answer, confidence, followups = self._synthesize_insight(
                    question, sql, columns, rows
                )
        except Exception as exc:  # noqa: BLE001
            answer = f"Query ran but insight synthesis failed: {exc}"
            confidence = 0.4
            followups = []

        trace.answer = answer
        trace.latency_ms["total"] = sum(trace.latency_ms.values())
        self.logger.write(trace)

        # 5) Update conversation history
        self.history.append({"q": question, "a": answer, "sql": sql})
        self.history = self.history[-6:]  # keep last 6 turns

        # 6) Cache
        if self.use_cache:
            query_cache.put(question, self.db_path, {
                "sql": sql,
                "columns": columns,
                "rows": [list(r) for r in rows],
                "answer": answer,
                "confidence": confidence,
                "followups": followups,
            })

        return AnalystResult(
            ok=True,
            question=question,
            sql=sql,
            guard=guard,
            columns=columns,
            rows=rows,
            answer=answer,
            confidence=confidence,
            followups=followups,
            latency_ms=trace.latency_ms,
            run_id=trace.run_id,
        )

    # ------------------------------------------------------------------ #
    # Manual SQL execution (for the "edit SQL" panel)
    # ------------------------------------------------------------------ #

    def run_manual_sql(self, sql: str, question: str = "(manual)") -> AnalystResult:
        trace = self.logger.new_trace(question)
        trace.sql = sql
        guard = validate_sql(sql)
        trace.guard = {"ok": guard.ok, "reason": guard.reason, "matched": guard.matched}
        if not guard.ok:
            return self._finalize_error(trace, guard.reason, sql=sql, guard=guard)
        try:
            with self.logger.timer(trace, "exec"):
                columns, rows = self._execute(sql)
        except sqlite3.Error as exc:
            return self._finalize_error(trace, f"SQL execution failed: {exc}", sql=sql)
        trace.executed = True
        trace.row_count = len(rows)
        trace.columns = columns
        trace.answer = f"Manual query returned {len(rows)} rows."
        trace.latency_ms["total"] = sum(trace.latency_ms.values())
        self.logger.write(trace)
        return AnalystResult(
            ok=True, question=question, sql=sql, guard=guard,
            columns=columns, rows=rows,
            answer=trace.answer,
            confidence=1.0,
            followups=[],
            latency_ms=trace.latency_ms,
            run_id=trace.run_id,
        )

    def reset_conversation(self) -> None:
        self.history = []

    # ------------------------------------------------------------------ #
    # Schema introspection (FK-aware)
    # ------------------------------------------------------------------ #

    def schema_description(self, force: bool = False) -> str:
        if self._schema_cache and not force:
            return self._schema_cache

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        try:
            tables = [r[0] for r in cur.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()]
            parts: List[str] = []
            for t in tables:
                cols = cur.execute(f"PRAGMA table_info({t})").fetchall()
                col_def = ", ".join(f"{c[1]} {c[2]}" for c in cols)
                fks = cur.execute(f"PRAGMA foreign_key_list({t})").fetchall()
                fk_txt = ""
                if fks:
                    fk_bits = [f"{fk[3]}→{fk[2]}({fk[4]})" for fk in fks]
                    fk_txt = f"\n  FK: {', '.join(fk_bits)}"
                sample = cur.execute(f"SELECT * FROM {t} LIMIT 2").fetchall()
                parts.append(f"TABLE {t} ({col_def}){fk_txt}\n  sample: {sample}")
            self._schema_cache = "\n\n".join(parts)
            return self._schema_cache
        finally:
            conn.close()

    # ------------------------------------------------------------------ #
    # LLM calls
    # ------------------------------------------------------------------ #

    _SQL_SYS = (
        "You are an expert SQLite analyst. Return exactly ONE SQL SELECT that "
        "answers the user's business question. Rules:\n"
        "- SQLite dialect only.\n"
        "- Only SELECT or WITH ... SELECT. No DDL, no writes, no PRAGMA, "
        "no ATTACH, no multiple statements.\n"
        "- Prefer explicit JOINs with table aliases.\n"
        "- Never use SELECT *.\n"
        "- Use foreign keys in the schema exactly as declared.\n"
        "- For 'last N months/days/year', use date('now', ...) filters.\n"
        "- Add ORDER BY and LIMIT when the question implies a top-N answer.\n"
        "- If the user is asking a follow-up, reuse context from prior turns.\n"
        "- Return ONLY the SQL. No code fences, no commentary."
    )

    def _history_snippet(self) -> str:
        if not self.history:
            return ""
        lines = ["Prior conversation (most recent last):"]
        for h in self.history[-3:]:
            lines.append(f"Q: {h['q']}")
            lines.append(f"SQL: {h['sql']}")
            lines.append(f"A: {h['a'][:200]}")
        return "\n".join(lines) + "\n\n"

    def _generate_sql(self, question: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0.0,
            messages=[
                {"role": "system", "content": self._SQL_SYS},
                {"role": "user", "content": (
                    f"{self._history_snippet()}"
                    f"Schema:\n{self.schema_description()}\n\n"
                    f"Question: {question}\n\nSQL:"
                )},
            ],
        )
        return _strip_code_fence(resp.choices[0].message.content or "")

    def _regenerate_sql(self, question: str, bad_sql: str, error: str) -> str:
        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0.0,
            messages=[
                {"role": "system", "content": self._SQL_SYS},
                {"role": "user", "content": (
                    f"Schema:\n{self.schema_description()}\n\n"
                    f"Question: {question}\n\n"
                    f"Your previous SQL failed:\n{bad_sql}\n\n"
                    f"SQLite error: {error}\n\n"
                    "Return a corrected single SELECT."
                )},
            ],
        )
        return _strip_code_fence(resp.choices[0].message.content or "")

    _INSIGHT_SYS = (
        "You are a senior business analyst. Given a question, its SQL, and "
        "the raw result rows, respond with a JSON object with exactly three "
        "keys:\n"
        '  {"answer": "...", "confidence": 0.0-1.0, "followups": ["...","...","..."]}\n'
        "- answer: 2-4 sentence executive insight. Lead with the direct answer. "
        "  Use currency + thousands separators. Highlight what stands out.\n"
        "- confidence: your certainty the SQL truly answers the question, "
        "  given the schema and result shape. 0.9+ for straightforward queries, "
        "  0.6-0.8 for ambiguous ones, lower if the result looks wrong.\n"
        "- followups: exactly 3 short, high-value follow-up questions the user "
        "  would likely ask next. Phrase them as the user would type.\n"
        "Return ONLY the JSON, no code fences."
    )

    def _synthesize_insight(
        self,
        question: str,
        sql: str,
        columns: List[str],
        rows: List[Tuple],
    ) -> Tuple[str, float, List[str]]:
        payload = {
            "question": question,
            "sql": sql,
            "columns": columns,
            "rows": rows[:50],
            "row_count_total": len(rows),
        }
        resp = self.client.chat.completions.create(
            model=self.model,
            temperature=0.3,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": self._INSIGHT_SYS},
                {"role": "user", "content": json.dumps(payload, default=str)},
            ],
        )
        text = (resp.choices[0].message.content or "{}").strip()
        try:
            data = json.loads(_strip_code_fence(text))
        except json.JSONDecodeError:
            return text, 0.5, []
        answer = str(data.get("answer", "")).strip()
        conf = float(data.get("confidence", 0.7))
        followups = [str(x).strip() for x in (data.get("followups") or []) if x]
        return answer, max(0.0, min(1.0, conf)), followups[:3]

    # ------------------------------------------------------------------ #
    # Execution
    # ------------------------------------------------------------------ #

    def _execute(self, sql: str) -> Tuple[List[str], List[Tuple]]:
        conn = open_readonly_connection(self.db_path)
        try:
            cur = conn.execute(sql)
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(self.max_rows)
            return columns, [tuple(r) for r in rows]
        finally:
            conn.close()

    def _finalize_error(
        self,
        trace: QueryTrace,
        message: str,
        sql: str = "",
        guard: Optional[GuardResult] = None,
    ) -> AnalystResult:
        trace.error = message
        trace.answer = message
        trace.latency_ms["total"] = sum(trace.latency_ms.values())
        self.logger.write(trace)
        return AnalystResult(
            ok=False,
            question=trace.question,
            sql=sql or trace.sql,
            guard=guard,
            answer=message,
            confidence=0.0,
            followups=[],
            error=message,
            latency_ms=trace.latency_ms,
            run_id=trace.run_id,
        )


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

_FENCE_RE = re.compile(r"^```(?:sql|json)?\s*|\s*```$", flags=re.IGNORECASE | re.MULTILINE)


def _strip_code_fence(text: str) -> str:
    return _FENCE_RE.sub("", text or "").strip()


if __name__ == "__main__":
    analyst = SQLAnalyst()
    for q in [
        "What is total revenue in the last 90 days?",
        "Break that down by region",
        "Which sales rep drove the most of that?",
    ]:
        print(f"\n=== {q}")
        r = analyst.ask(q)
        print("SQL       :", r.sql)
        print("Answer    :", r.answer)
        print("Confidence:", r.confidence)
        print("Follow-ups:", r.followups)
        print("Latency   :", r.latency_ms)

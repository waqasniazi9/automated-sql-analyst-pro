"""
sql_guard.py
------------
Multi-layer safety validator for LLM-generated SQL.

The assignment brief only asks for a keyword check on DROP/DELETE/ALTER,
but that alone is trivially bypassed (e.g. "DR""OP TABLE" or Unicode
homoglyphs). A production-grade validator layers four independent checks:

    1) SQL comment & string stripping
       Comments (`-- ...`, `/* ... */`) and string literals are removed
       before scanning, so keyword checks can't be smuggled inside them.

    2) Token blocklist
       We tokenize the stripped SQL and match keywords case-insensitively
       against a wide blocklist covering DDL, DML, admin, and pragma
       statements — not just DROP/DELETE/ALTER.

    3) Statement count
       Rejects multi-statement inputs (e.g. "SELECT ...; DROP ...").
       Only a single SELECT is allowed.

    4) Read-only enforcement at execution time
       Callers open the connection with `PRAGMA query_only = 1` so that
       even if a malicious statement slips past the parser, SQLite will
       refuse to mutate the database.

Returns a GuardResult with:
    - ok:       True if safe to execute
    - reason:   Human-readable rejection reason (empty when ok=True)
    - matched:  List of offending keywords found
    - cleaned:  The SQL with comments/strings stripped (used for scanning)
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List


# --------------------------------------------------------------------------- #
# Blocklist
# --------------------------------------------------------------------------- #

DANGEROUS_KEYWORDS = {
    # DDL
    "DROP", "ALTER", "CREATE", "TRUNCATE", "RENAME",
    # DML (writes)
    "INSERT", "UPDATE", "DELETE", "REPLACE", "MERGE", "UPSERT",
    # Admin / meta
    "GRANT", "REVOKE", "ATTACH", "DETACH", "VACUUM", "REINDEX",
    "PRAGMA", "ANALYZE",
    # Escape hatches
    "EXEC", "EXECUTE", "CALL",
    # SQLite-specific extensions
    "LOAD_EXTENSION",
}

REQUIRED_STARTS = {"SELECT", "WITH"}  # only read queries allowed


# --------------------------------------------------------------------------- #
# Result type
# --------------------------------------------------------------------------- #

@dataclass
class GuardResult:
    ok: bool
    reason: str = ""
    matched: List[str] = field(default_factory=list)
    cleaned: str = ""


# --------------------------------------------------------------------------- #
# Public API
# --------------------------------------------------------------------------- #

def validate_sql(sql: str) -> GuardResult:
    """
    Runs every safety check in order. Returns as soon as one fails.
    """
    if not sql or not sql.strip():
        return GuardResult(False, "Empty query.")

    cleaned = _strip_comments_and_strings(sql)

    # 1) Must start with SELECT or WITH (read-only)
    head = _first_token(cleaned)
    if head not in REQUIRED_STARTS:
        return GuardResult(
            False,
            f"Only SELECT/WITH queries are allowed (got '{head}').",
            cleaned=cleaned,
        )

    # 2) Must not contain multiple statements
    if _statement_count(cleaned) > 1:
        return GuardResult(
            False,
            "Multiple SQL statements are not allowed.",
            cleaned=cleaned,
        )

    # 3) Blocklist scan on tokens
    tokens = _tokens(cleaned)
    hits = sorted(set(t for t in tokens if t.upper() in DANGEROUS_KEYWORDS))
    if hits:
        return GuardResult(
            False,
            f"Unsafe query rejected: contains forbidden keyword(s): {', '.join(hits)}.",
            matched=hits,
            cleaned=cleaned,
        )

    return GuardResult(True, cleaned=cleaned)


# --------------------------------------------------------------------------- #
# Internals
# --------------------------------------------------------------------------- #

_STRING_RE = re.compile(r"'([^'\\]|\\.)*'|\"([^\"\\]|\\.)*\"")
_LINE_COMMENT_RE = re.compile(r"--[^\n]*")
_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", flags=re.DOTALL)
_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


def _strip_comments_and_strings(sql: str) -> str:
    """Remove SQL comments and string literals so they can't hide keywords."""
    sql = _BLOCK_COMMENT_RE.sub(" ", sql)
    sql = _LINE_COMMENT_RE.sub(" ", sql)
    sql = _STRING_RE.sub("''", sql)
    return sql


def _first_token(sql: str) -> str:
    m = _TOKEN_RE.search(sql)
    return m.group(0).upper() if m else ""


def _tokens(sql: str) -> List[str]:
    return _TOKEN_RE.findall(sql)


def _statement_count(sql: str) -> int:
    """
    Count top-level statements. Trailing semicolons don't count.
    """
    parts = [p.strip() for p in sql.split(";")]
    parts = [p for p in parts if p]
    return len(parts) or 1


# --------------------------------------------------------------------------- #
# Runtime read-only enforcement
# --------------------------------------------------------------------------- #

def open_readonly_connection(db_path: str):
    """
    Open a SQLite connection that CANNOT mutate the database, even if a
    malicious query slips past the guard. Uses PRAGMA query_only=1.
    """
    import sqlite3
    conn = sqlite3.connect(db_path)
    conn.execute("PRAGMA query_only = 1;")
    return conn


# --------------------------------------------------------------------------- #
# Self-test
# --------------------------------------------------------------------------- #

if __name__ == "__main__":
    tests = [
        ("SELECT * FROM sales LIMIT 5;", True),
        ("select name, sum(total) from sales group by name;", True),
        ("WITH t AS (SELECT * FROM sales) SELECT COUNT(*) FROM t;", True),
        ("DROP TABLE sales;", False),
        ("SELECT * FROM sales; DROP TABLE sales;", False),
        ("SELECT * FROM sales -- ; DROP TABLE sales", True),
        ("SELECT 'DROP TABLE sales' AS trick FROM sales;", True),
        ("DELETE FROM sales WHERE 1=1;", False),
        ("PRAGMA table_info(sales);", False),
        ("UPDATE sales SET total = 0;", False),
        ("SELECT load_extension('evil.so');", False),
        ("INSERT INTO sales VALUES (1,1,1,1,1,1,'2025-01-01');", False),
        ("", False),
    ]
    for q, expected in tests:
        r = validate_sql(q)
        ok = "PASS" if r.ok == expected else "FAIL"
        print(f"[{ok}] expected={expected} ok={r.ok} reason={r.reason!r}")

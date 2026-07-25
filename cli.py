"""
cli.py
------
Interactive terminal for the Automated SQL Analyst.

Usage:
    python cli.py
    python cli.py --db custom.db
    python cli.py --once "top 5 customers by revenue"
"""

from __future__ import annotations

import argparse
import sys

from sql_agent import SQLAnalyst


def _print_result(r) -> None:
    print()
    if not r.ok:
        print(f"⛔  {r.answer}")
        if r.sql:
            print(f"    SQL: {r.sql}")
        return

    print(f"💡  {r.answer}")
    print(f"    ⏱  {r.latency_ms.get('total', 0)} ms "
          f"(sql {r.latency_ms.get('sql_gen', 0)}ms · "
          f"exec {r.latency_ms.get('exec', 0)}ms · "
          f"insight {r.latency_ms.get('insight', 0)}ms)")
    print(f"    📝 SQL: {r.sql}")

    if r.rows:
        col_widths = [
            max(len(str(c)), max((len(str(row[i])) for row in r.rows), default=0))
            for i, c in enumerate(r.columns)
        ]
        header = " | ".join(c.ljust(w) for c, w in zip(r.columns, col_widths))
        sep = "-+-".join("-" * w for w in col_widths)
        print("\n    " + header)
        print("    " + sep)
        for row in r.rows[:20]:
            print("    " + " | ".join(
                str(v).ljust(w) for v, w in zip(row, col_widths)
            ))
        if len(r.rows) > 20:
            print(f"    ... ({len(r.rows) - 20} more rows)")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=None, help="Override SALES_DB")
    parser.add_argument("--once", default=None, help="Run a single question and exit")
    args = parser.parse_args()

    kwargs = {}
    if args.db:
        kwargs["db_path"] = args.db
    analyst = SQLAnalyst(**kwargs)

    print("Automated SQL Analyst — ask a business question, get a data-backed answer.")
    print("Type 'exit' to quit.\n")

    if args.once:
        _print_result(analyst.ask(args.once))
        return

    while True:
        try:
            q = input("❓  ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            continue
        if q.lower() in {"exit", "quit"}:
            break
        try:
            _print_result(analyst.ask(q))
        except Exception as exc:  # noqa: BLE001
            print(f"Error: {exc}", file=sys.stderr)


if __name__ == "__main__":
    main()

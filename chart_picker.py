"""
chart_picker.py
---------------
Smart chart-type selection based on result shape.

Rules (in priority order):
  1. Empty          -> no chart
  2. Single scalar  -> KPI card
  3. 2 columns, first is date/month, second numeric  -> LINE
  4. 2 columns, first categorical, second numeric    -> BAR
  5. 2 columns, first categorical, second numeric, ≤6 rows -> allow PIE
  6. 3+ columns with 1 categorical + 1 date + 1 numeric -> stacked bar
  7. Otherwise -> TABLE only
"""

from __future__ import annotations

import re
from typing import Any, List, Optional, Sequence, Tuple

DATE_LIKE_RE = re.compile(r"^\d{4}([-/]\d{1,2}([-/]\d{1,2})?)?$")


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _is_date_like(v: Any) -> bool:
    if v is None:
        return False
    if isinstance(v, str):
        return bool(DATE_LIKE_RE.match(v.strip()))
    return False


def pick_chart(
    columns: Sequence[str], rows: Sequence[Sequence[Any]]
) -> Tuple[str, Optional[dict]]:
    """
    Returns ("chart_type", meta) where chart_type is one of:
      'none', 'kpi', 'line', 'bar', 'pie', 'stacked_bar', 'table'
    """
    if not rows:
        return "none", None
    if len(rows) == 1 and len(columns) == 1 and _is_number(rows[0][0]):
        return "kpi", {"label": columns[0], "value": rows[0][0]}

    n_cols = len(columns)
    if n_cols == 2:
        c0_vals = [r[0] for r in rows]
        c1_vals = [r[1] for r in rows]
        c1_numeric = all(_is_number(v) for v in c1_vals if v is not None)

        if not c1_numeric:
            return "table", None

        if all(_is_date_like(v) for v in c0_vals):
            return "line", {"x": columns[0], "y": columns[1]}

        if len(rows) <= 6:
            return "pie", {"labels": columns[0], "values": columns[1]}

        return "bar", {"x": columns[0], "y": columns[1]}

    if n_cols == 3:
        c0, c1, c2 = [r[0] for r in rows], [r[1] for r in rows], [r[2] for r in rows]
        if all(_is_date_like(v) for v in c1) and all(_is_number(v) for v in c2):
            return "stacked_bar", {"category": columns[0], "x": columns[1], "y": columns[2]}

    return "table", None

"""
exporter.py
-----------
Board-ready exports of a query result: CSV, Excel, and PDF.

Uses only openpyxl (Excel) and reportlab (PDF) — no LaTeX or Word required.
Returns bytes so Streamlit can offer download buttons directly.
"""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any, List, Sequence


def to_csv_bytes(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    import csv
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(columns)
    for r in rows:
        w.writerow(r)
    return buf.getvalue().encode("utf-8")


def to_xlsx_bytes(columns: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = "Result"

    header_fill = PatternFill("solid", fgColor="1F2937")
    header_font = Font(bold=True, color="FFFFFF")

    for i, c in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=i, value=str(c))
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="left")

    for ri, r in enumerate(rows, start=2):
        for ci, v in enumerate(r, start=1):
            ws.cell(row=ri, column=ci, value=v)

    # Auto column widths (naive)
    for ci, c in enumerate(columns, start=1):
        maxlen = max([len(str(c))] + [len(str(r[ci - 1])) for r in rows[:200]])
        ws.column_dimensions[ws.cell(row=1, column=ci).column_letter].width = min(60, maxlen + 2)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_pdf_bytes(
    question: str,
    answer: str,
    sql: str,
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> bytes:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import inch
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
        Preformatted,
    )

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=LETTER,
        rightMargin=0.7 * inch, leftMargin=0.7 * inch,
        topMargin=0.6 * inch, bottomMargin=0.6 * inch,
        title="Automated SQL Analyst Report",
    )
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "body", parent=styles["BodyText"], fontSize=10, leading=14
    )
    h1 = ParagraphStyle(
        "h1", parent=styles["Heading1"], fontSize=18, textColor=colors.HexColor("#1F2937")
    )
    label = ParagraphStyle(
        "label", parent=styles["BodyText"], fontSize=9, textColor=colors.grey
    )

    story = [
        Paragraph("Automated SQL Analyst — Insight Report", h1),
        Paragraph(datetime.now().strftime("%B %d, %Y · %H:%M"), label),
        Spacer(1, 0.2 * inch),

        Paragraph("<b>Question</b>", label),
        Paragraph(question, body),
        Spacer(1, 0.15 * inch),

        Paragraph("<b>Insight</b>", label),
        Paragraph(answer, body),
        Spacer(1, 0.15 * inch),

        Paragraph("<b>Generated SQL</b>", label),
        Preformatted(sql, ParagraphStyle(
            "code", fontName="Courier", fontSize=8, leading=10,
            leftIndent=6, backColor=colors.HexColor("#F3F4F6"),
        )),
        Spacer(1, 0.2 * inch),

        Paragraph("<b>Result</b>", label),
    ]

    if rows:
        data = [list(columns)] + [list(map(_stringify, r)) for r in rows[:80]]
        tbl = Table(data, repeatRows=1)
        tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, 0), 6),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#E5E7EB")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1),
                 [colors.white, colors.HexColor("#F9FAFB")]),
            ])
        )
        story.append(tbl)
        if len(rows) > 80:
            story.append(Paragraph(
                f"<i>... {len(rows) - 80} more rows omitted</i>", label
            ))
    else:
        story.append(Paragraph("No rows returned.", body))

    doc.build(story)
    return buf.getvalue()


def _stringify(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:,.2f}"
    return str(v)

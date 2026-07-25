"""
dashboard.py  (Pro)
-------------------
Client-demo dashboard for the Automated SQL Analyst (Pro).

Features that clients notice immediately:
- Chat-style thread with prior questions & answers.
- Confidence score bar on every answer.
- One-click follow-up suggestions.
- Smart auto-charts (line / bar / pie / stacked bar).
- Editable SQL with re-validation and re-execute.
- Export to CSV / Excel / PDF.
- Session sidebar with history + audit log tab.
- Cache indicator ("served from cache · 1 ms").
- Guard rejection banner styled as a real security incident.

Run:
    streamlit run dashboard.py
"""

from __future__ import annotations
import query_cache
from sql_agent import SALES_DB, SQLAnalyst
from query_logger import DEFAULT_LOG_FILE, load_traces
from exporter import to_csv_bytes, to_pdf_bytes, to_xlsx_bytes
from chart_picker import pick_chart

import os
from datetime import datetime
from pathlib import Path

import pandas as pd
import streamlit as st

# ------------------------------------------------------------------ #
# Read OpenAI key from Streamlit secrets when deployed to the cloud.
# Falls back to .env for local development.
# ------------------------------------------------------------------ #
try:
    if "OPENAI_API_KEY" in st.secrets and not os.getenv("OPENAI_API_KEY"):
        os.environ["OPENAI_API_KEY"] = st.secrets["OPENAI_API_KEY"]
    if "OPENAI_MODEL" in st.secrets and not os.getenv("OPENAI_MODEL"):
        os.environ["OPENAI_MODEL"] = st.secrets["OPENAI_MODEL"]
except Exception:
    pass  # local run without secrets.toml

# ------------------------------------------------------------------ #
# Public-demo mode: cap queries per session so a shared demo URL can't
# burn the owner's OpenAI budget.
# Toggle via env var DEMO_MODE=1 (set in Streamlit Cloud secrets).
# ------------------------------------------------------------------ #
try:
    if "DEMO_MODE" in st.secrets and not os.getenv("DEMO_MODE"):
        os.environ["DEMO_MODE"] = str(st.secrets["DEMO_MODE"])
    if "DEMO_QUERY_LIMIT" in st.secrets and not os.getenv("DEMO_QUERY_LIMIT"):
        os.environ["DEMO_QUERY_LIMIT"] = str(st.secrets["DEMO_QUERY_LIMIT"])
except Exception:
    pass

DEMO_MODE = os.getenv("DEMO_MODE", "0") == "1"
DEMO_QUERY_LIMIT = int(os.getenv("DEMO_QUERY_LIMIT", "15"))


# --------------------------------------------------------------------------- #
# Page config + custom CSS
# --------------------------------------------------------------------------- #

st.set_page_config(
    page_title="Automated SQL Analyst — Pro",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .main-title {
        font-size: 2rem; font-weight: 800;
        background: linear-gradient(90deg, #6366F1 0%, #10B981 100%);
        -webkit-background-clip: text; -webkit-text-fill-color: transparent;
        margin-bottom: 0.2rem;
    }
    .subtitle { color: #6B7280; margin-bottom: 1.5rem; }
    .qa-card {
        border-radius: 14px; padding: 16px 18px; margin: 10px 0;
        background: rgba(99, 102, 241, 0.06);
        border-left: 4px solid #6366F1;
    }
    .qa-question { font-weight: 700; color: #111827; }
    .qa-answer { color: #1F2937; margin-top: 6px; line-height: 1.5; }
    .meta { color: #6B7280; font-size: 0.85rem; margin-top: 6px; }
    .guard-block {
        border-radius: 12px; padding: 14px; margin: 10px 0;
        background: rgba(239, 68, 68, 0.08);
        border-left: 4px solid #EF4444; color: #7F1D1D;
    }
    .cache-badge {
        display: inline-block; padding: 2px 8px; border-radius: 999px;
        background: #ECFDF5; color: #047857; font-size: 0.75rem; font-weight: 600;
    }
    .confidence-bar {
        height: 8px; border-radius: 4px; background: #E5E7EB; overflow: hidden;
        margin: 4px 0 10px 0;
    }
    .confidence-fill { height: 100%; }
    .stButton>button { border-radius: 10px !important; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

st.markdown('<div class="main-title">Automated SQL Analyst — Pro</div>',
            unsafe_allow_html=True)
st.markdown(
    '<div class="subtitle">Ask business questions in plain English. '
    'Multi-layer safety, conversational memory, and board-ready exports.</div>',
    unsafe_allow_html=True,
)


# --------------------------------------------------------------------------- #
# Session state
# --------------------------------------------------------------------------- #

# Auto-seed the sales.db if it doesn't exist yet (cloud cold-start).
if not Path(SALES_DB).exists():
    with st.spinner("First run — seeding demo database (one-time)..."):
        try:
            import seed_db
            seed_db.seed(SALES_DB)
        except Exception as exc:  # noqa: BLE001
            st.error(f"Could not seed demo database: {exc}")
            st.stop()

if "analyst" not in st.session_state:
    try:
        st.session_state["analyst"] = SQLAnalyst()
    except Exception as exc:  # noqa: BLE001
        st.error(f"Could not start analyst: {exc}")
        st.stop()

if "thread" not in st.session_state:
    st.session_state["thread"] = []  # list[AnalystResult]

if "pending_question" not in st.session_state:
    st.session_state["pending_question"] = ""

if "query_count" not in st.session_state:
    st.session_state["query_count"] = 0

analyst: SQLAnalyst = st.session_state["analyst"]

# ------------------------------------------------------------------ #
# Demo mode banner
# ------------------------------------------------------------------ #

if DEMO_MODE:
    remaining = max(0, DEMO_QUERY_LIMIT - st.session_state["query_count"])
    st.info(
        f"🎬  **Live Demo Mode** — you have **{remaining} of {DEMO_QUERY_LIMIT}** "
        f"free questions in this session. Loving it? "
        f"[Hire me](https://wa.me/923064896120) to install on your database.",
        icon="💡",
    )

# --------------------------------------------------------------------------- #
# Sidebar
# --------------------------------------------------------------------------- #

with st.sidebar:
    st.header("Database")
    st.code(str(Path(SALES_DB).resolve()), language="text")

    with st.expander("Schema (FK-aware)", expanded=False):
        st.code(analyst.schema_description(), language="sql")

    st.divider()
    st.header("Try these")
    example_qs = [
        "What is total revenue in the last 90 days?",
        "Top 5 products by revenue overall",
        "Which region has the highest average deal size?",
        "How many customers signed up in each of the last 6 months?",
        "Revenue by product category, month over month",
        "Who are our top 10 customers by lifetime value?",
        "Which sales rep has the best conversion by segment?",
        "How many customers churned in the last 3 months?",
    ]
    for q in example_qs:
        if st.button(q, use_container_width=True, key=f"ex_{q}"):
            st.session_state["pending_question"] = q
            st.rerun()

    st.divider()
    st.header("Session")
    if st.button("🔄 Reset conversation", use_container_width=True):
        analyst.reset_conversation()
        st.session_state["thread"] = []
        st.rerun()
    n_cache, _ = query_cache.stats()
    st.caption(f"Cache entries: {n_cache}")
    if st.button("🗑  Clear cache", use_container_width=True):
        n = query_cache.clear()
        st.toast(f"Cleared {n} cached queries.")


# --------------------------------------------------------------------------- #
# Ask box
# --------------------------------------------------------------------------- #

col_q, col_go = st.columns([6, 1])
with col_q:
    q_default = st.session_state.pop("pending_question", "")
    question = st.text_input(
        "Ask a business question",
        value=q_default,
        placeholder="e.g., What is total revenue in the last 90 days?",
        key="q_input",
        label_visibility="collapsed",
    )
with col_go:
    run = st.button("Ask", type="primary", use_container_width=True)

if run and question.strip():
<< << << < HEAD
   # Enforce demo query limit
   if DEMO_MODE and st.session_state["query_count"] >= DEMO_QUERY_LIMIT:
        st.error(
            f"🚫  You've used all {DEMO_QUERY_LIMIT} demo questions in this session. "
            f"[DM me on WhatsApp](https://wa.me/923064896120) to install "
            f"the full unlimited version on your own database — takes 1 week, "
            f"ROI in the first month.",
            icon="🎯",
        )
    else:
        with st.spinner("Generating SQL → validating → executing → summarizing…"):
            result = analyst.ask(question.strip())
            st.session_state["thread"].append(result)
            # Only count successful, non-cached queries against the limit
            if result.ok and not result.from_cache:
                st.session_state["query_count"] += 1
== =====
   with st.spinner("Generating SQL → validating → executing → summarizing…"):
        result = analyst.ask(question.strip())
        st.session_state["thread"].append(result)
>>>>>> > 6c1ad2c459ec1a91f9408234e55cd859e593ae1e


# --------------------------------------------------------------------------- #
# Render conversation thread (newest first)
# --------------------------------------------------------------------------- #

def _confidence_bar(conf: float) -> str:
    pct = int(round(conf * 100))
    if conf >= 0.85:
        color = "#10B981"
    elif conf >= 0.6:
        color = "#F59E0B"
    else:
        color = "#EF4444"
    return (
        f'<div class="confidence-bar">'
        f'<div class="confidence-fill" style="width:{pct}%;background:{color};"></div>'
        f'</div><div class="meta">Confidence: <b>{pct}%</b></div>'
    )


def _render_chart(columns, rows) -> None:
    chart_type, meta = pick_chart(columns, rows)
    if chart_type in ("none", "table") or not rows:
        return
    df = pd.DataFrame(rows, columns=columns)

    if chart_type == "kpi":
        st.metric(meta["label"], f"{meta['value']:,.2f}")
        return

    if chart_type == "line":
        try:
            df[meta["x"]] = pd.to_datetime(df[meta["x"]])
        except Exception:
            pass
        st.line_chart(df, x=meta["x"], y=meta["y"])
        return

    if chart_type == "bar":
        st.bar_chart(df, x=meta["x"], y=meta["y"])
        return

    if chart_type == "pie":
        # Streamlit has no native pie; use altair
        try:
            import altair as alt
            chart = (
                alt.Chart(df).mark_arc(innerRadius=50).encode(
                    theta=alt.Theta(field=meta["values"], type="quantitative"),
                    color=alt.Color(field=meta["labels"], type="nominal"),
                    tooltip=list(df.columns),
                )
            )
            st.altair_chart(chart, use_container_width=True)
        except Exception:
            st.bar_chart(df, x=meta["labels"], y=meta["values"])
        return

    if chart_type == "stacked_bar":
        try:
            import altair as alt
            chart = (
                alt.Chart(df).mark_bar().encode(
                    x=meta["x"], y=meta["y"], color=meta["category"],
                    tooltip=list(df.columns),
                )
            )
            st.altair_chart(chart, use_container_width=True)
        except Exception:
            st.bar_chart(df)


thread = st.session_state["thread"]
if not thread:
    st.info("Ask a question above, or click a suggestion in the sidebar.")

for idx, r in enumerate(reversed(thread)):
    real_idx = len(thread) - 1 - idx

    st.markdown(
        f'<div class="qa-card">'
        f'<div class="qa-question">Q: {r.question}</div>',
        unsafe_allow_html=True,
    )

    if not r.ok:
        st.markdown(
            f'<div class="guard-block">⛔ {r.answer}</div>',
            unsafe_allow_html=True,
        )
        if r.sql:
            with st.expander("Rejected SQL"):
                st.code(r.sql, language="sql")
        st.markdown('</div>', unsafe_allow_html=True)
        continue

    # Answer + cache badge
    cache_badge = (
        '<span class="cache-badge">served from cache · instant</span>'
        if r.from_cache else ""
    )
    st.markdown(
        f'<div class="qa-answer">💡 {r.answer} {cache_badge}</div>',
        unsafe_allow_html=True,
    )
    st.markdown(_confidence_bar(r.confidence), unsafe_allow_html=True)

    lat = r.latency_ms
    st.markdown(
        f'<div class="meta">⏱ total {lat.get("total", 0)} ms · '
        f'sql {lat.get("sql_gen", 0)} · exec {lat.get("exec", 0)} · '
        f'insight {lat.get("insight", 0)} · '
        f'{len(r.rows)} rows returned</div>',
        unsafe_allow_html=True,
    )

    # Follow-ups
    if r.followups:
        st.caption("Suggested follow-ups")
        cols = st.columns(len(r.followups))
        for i, fu in enumerate(r.followups):
            if cols[i].button(fu, key=f"fu_{real_idx}_{i}", use_container_width=True):
                st.session_state["pending_question"] = fu
                st.rerun()

    # Chart + table + SQL + exports
    tabs = st.tabs(["📈 Chart", "📄 Table", "🧾 SQL (editable)", "⬇️ Export"])

    with tabs[0]:
        if r.rows:
            _render_chart(r.columns, r.rows)
        else:
            st.info("No rows returned.")

    with tabs[1]:
        if r.rows:
            df = pd.DataFrame(r.rows, columns=r.columns)
            st.dataframe(df, use_container_width=True, hide_index=True)
        else:
            st.info("No rows returned.")

    with tabs[2]:
        edited = st.text_area(
            "SQL", value=r.sql, height=160, key=f"sql_edit_{real_idx}"
        )
        if st.button("Re-run edited SQL", key=f"rerun_{real_idx}"):
            with st.spinner("Validating and executing…"):
                new_r = analyst.run_manual_sql(edited, question=r.question)
                st.session_state["thread"].append(new_r)
                st.rerun()

    with tabs[3]:
        if r.rows:
            csv_b = to_csv_bytes(r.columns, r.rows)
            xlsx_b = to_xlsx_bytes(r.columns, r.rows)
            pdf_b = to_pdf_bytes(r.question, r.answer,
                                 r.sql, r.columns, r.rows)
            stamp = datetime.now().strftime("%Y%m%d_%H%M")
            c1, c2, c3 = st.columns(3)
            c1.download_button(
                "⬇️ CSV", data=csv_b,
                file_name=f"report_{stamp}.csv", mime="text/csv",
                key=f"dl_csv_{real_idx}",
                use_container_width=True,
            )
            c2.download_button(
                "⬇️ Excel", data=xlsx_b,
                file_name=f"report_{stamp}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key=f"dl_xlsx_{real_idx}",
                use_container_width=True,
            )
            c3.download_button(
                "⬇️ PDF report", data=pdf_b,
                file_name=f"report_{stamp}.pdf", mime="application/pdf",
                key=f"dl_pdf_{real_idx}",
                use_container_width=True,
            )
        else:
            st.info("Nothing to export yet.")

    st.markdown('</div>', unsafe_allow_html=True)


# --------------------------------------------------------------------------- #
# Audit log tab at the bottom
# --------------------------------------------------------------------------- #

with st.expander("🔒 Audit log (compliance)", expanded=False):
    traces = load_traces(DEFAULT_LOG_FILE)
    if not traces:
        st.info("No queries logged yet.")
    else:
        hist = pd.DataFrame([{
            "run_id": t["run_id"],
            "time": t["ts"],
            "question": t["question"],
            "executed": t.get("executed", False),
            "row_count": t.get("row_count", 0),
            "guard_ok": t.get("guard", {}).get("ok"),
            "guard_reason": t.get("guard", {}).get("reason", ""),
            "total_ms": t.get("latency_ms", {}).get("total", 0),
        } for t in traces[-100:][::-1]])
        st.dataframe(hist, use_container_width=True, hide_index=True)

        total = len(traces)
        blocked = sum(1 for t in traces if not t.get(
            "guard", {}).get("ok", True))
        executed = sum(1 for t in traces if t.get("executed"))
        avg_ms = int(pd.Series(
            [t.get("latency_ms", {}).get("total", 0) for t in traces]
        ).mean()) if traces else 0

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total questions", f"{total}")
        c2.metric("Executed", f"{executed}")
        c3.metric("Blocked by guard", f"{blocked}")
        c4.metric("Avg latency", f"{avg_ms} ms")

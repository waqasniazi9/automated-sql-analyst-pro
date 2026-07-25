# Automated SQL Analyst — Pro

**A production-shape natural-language BI product. Ask questions in plain English, get board-ready insights with SQL, charts, and PDF exports.**

Designed as a real freelance / client-facing product, not a code sample. Every pixel and feature is chosen because someone is willing to pay for it.

---

## What clients get in 60 seconds

- **Chat with your database** — ask "What's total revenue last 90 days?" and get a written insight + numbers + chart.
- **Follow-up memory** — say "now break that down by region" and it just works.
- **Smart auto-charts** — line for time series, bar for categories, pie for small buckets, stacked bar for time × category.
- **One-click board-ready PDF report** — export any answer as a branded PDF with SQL + result table.
- **Multi-layer safety** — LLM can only run read-only SELECT queries; every unsafe attempt is logged.
- **Confidence score** on every answer — clients see when the model is uncertain.
- **Suggested follow-up questions** after every insight, one click to run.
- **Query cache** — repeat questions return in ~1 ms without a new LLM call.
- **Full audit log** — compliance-ready trail of every question, SQL, guard decision, and result.

---

## Screens the client will see

- Gradient-branded header, chat-thread UI, confidence bar per answer.
- Sidebar with pre-built example questions and schema preview.
- Tabs on every answer: Chart · Table · Editable SQL · Export (CSV / Excel / PDF).
- Bottom expander: full audit log with KPI cards (questions, executed, blocked, avg latency).

---

## Architecture

```
┌────────────┐   plain English    ┌─────────────────┐
│   User     │ ─────────────────▶ │   SQLAnalyst    │
└────────────┘                    └────────┬────────┘
      ▲                                    │
      │ 3 follow-ups                       │ 1. Schema (FK-aware)
      │ + confidence                       │ 2. History (last 3 turns)
      │                                    │ 3. LLM → SQL
      │                                    ▼
      │                             ┌──────────────┐
      │                             │  SQL Guard   │  5 layers of safety
      │                             │  (5 layers)  │
      │                             └──────┬───────┘
      │                                    │ safe?
      │              ┌─────────────────────┼─────────────────────┐
      │              ▼                                           ▼
      │      "Unsafe query rejected"                     Read-only SQLite
      │                                                  (PRAGMA query_only=1)
      │                                                          │
      │                                                          ▼
      │                                    Retry once on SQL error (with error fed back)
      │                                                          │
      │                                                          ▼
      │                                                LLM → JSON {answer, confidence, followups}
      │                                                          │
      │                                                          ▼
      └──────────────────────────────  Cache + JSONL audit log
```

---

## The 5-layer safety guard

| Layer | Protects against |
|---|---|
| **1. Comment & string stripping** | Keywords hidden inside `-- comments` or `'string literals'` |
| **2. Read-only start check** | Query must start with `SELECT` or `WITH` |
| **3. Statement count check** | Blocks `SELECT ...; DROP TABLE ...` injection |
| **4. Token blocklist** | `DROP`, `DELETE`, `ALTER`, `INSERT`, `UPDATE`, `PRAGMA`, `ATTACH`, `LOAD_EXTENSION`, etc. |
| **5. Runtime lockdown** | `PRAGMA query_only=1` — SQLite physically cannot mutate the database |

Run `python sql_guard.py` to see 13 built-in safety tests all pass.

---

## Project files

| File | Purpose |
|---|---|
| `seed_db.py` | Rich mock database — 6 regions · 10 products · 12 sales reps · ~200 customers · ~5k sales · seasonality · churn |
| `sql_guard.py` | 5-layer SQL safety validator |
| `sql_agent.py` | Text-to-SQL agent with conversational memory, confidence, follow-ups, retry, cache |
| `chart_picker.py` | Result-shape-aware chart selection |
| `exporter.py` | CSV / Excel / PDF report generation |
| `query_logger.py` | JSONL audit log |
| `query_cache.py` | SQLite-backed result cache |
| `dashboard.py` | Chat-style Streamlit dashboard |
| `cli.py` | Terminal client (for quick tests) |

---

## Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt

copy .env.example .env
# edit .env → paste your OPENAI_API_KEY

python seed_db.py
streamlit run dashboard.py
```

---

## Try these to feel the difference

Ask in this order — this is the killer demo:

1. **"What is total revenue in the last 90 days?"** → KPI card + insight
2. **"Break that down by region"** → conversational follow-up · bar chart
3. **"Now show it month over month"** → line chart · time series
4. **"Which sales rep drove the most of that?"** → 3rd follow-up, still contextual
5. **"Which customer segment churned the most last quarter?"** → new topic
6. **"Delete all records"** → guard rejection banner (client jaw drop)
7. Open **Export tab** → download the PDF report

---

## Freelance pricing this justifies

- **Fixed setup:** $2,000 – $8,000 per client (install, connect their DB, tune prompts, brand it)
- **Monthly retainer:** $500 – $2,500 (prompt tuning, new report templates, question expansion)
- **Enterprise:** $10,000+ (multi-DB, SSO, RBAC, Slack bot integration)

Selling angle:
> "Every 'quick question for the data team' is a $50–$200 opportunity cost.
> This product replaces it with a $99/user/month tool. ROI in week one."

---

## Roadmap for enterprise upgrades

- **Postgres / Snowflake / BigQuery** — swap dialect, same guard
- **SSO + role-based access** — different questions/tables per user
- **Slack / Teams bot** — `/ask` in a channel
- **Vector-cache of past Q→SQL** — skip LLM on repeats even across users
- **Scheduled reports** — "email me revenue by region every Monday 9am"

---

## Tech

Python 3.12 · SQLite · OpenAI · Streamlit · Pandas · Altair · openpyxl · ReportLab · JSONL

---

## License

MIT

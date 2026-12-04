# AI Business and Finance Analyst

[![CI](https://github.com/adamgobran/ai_business_finance_analyst/actions/workflows/ci.yml/badge.svg)](https://github.com/adamgobran/ai_business_finance_analyst/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**Upload a CSV or Excel file and get verified KPIs, trends, anomalies, forecasts and plain-English answers, where Python and SQL compute every number and the AI never does.**

**Try it:** [ai-business-finance-analyst.streamlit.app](https://ai-business-finance-analyst.streamlit.app)

- **Live demo:** [ai-business-finance-analyst.streamlit.app](https://ai-business-finance-analyst.streamlit.app)
- **Demo video:** [docs/demo/demo.mp4](docs/demo/demo.mp4) (see [Demo](#demo))

## The problem
Business data lives in spreadsheets. Getting a trustworthy analysis means cleaning, charting and
querying by hand, and asking an LLM directly gives fluent answers with numbers you cannot trust.
This app does the analysis in code and uses the LLM only as a translator and explainer, so every
number can be traced to a calculation and the SQL behind it.

## Features (Mode 1: analyse your data)
- **Load** CSV (any common delimiter and encoding) or Excel (pick a sheet).
- **Clean automatically** with a full report of every change: names, whitespace, casing, currency,
  mixed date formats, duplicates, missing values, and number formats (`1,234.56` or `1.234,56`).
- **Profile** columns into roles (date, measure, dimension, identifier, free text, flag).
- **KPIs** with definition, formula and SQL, each double-checked against DuckDB.
- **Trends:** direction and strength (regression with significance test), seasonality, latest change.
- **Anomalies:** spikes, drops and collapsing segments, with method, threshold and reproducing SQL.
- **Forecast:** Holt-Winters, backtested against a naive baseline and shown only if it wins, with a 95% interval.
- **Dashboard:** choose a measure, dimension and date range; every chart's SQL is shown.
- **Ask your data:** questions in plain English, answered from one validated SQL query that is always shown.
- **Insights:** executive summary and recommendations, each linked to a verified finding.
- **Demo mode** without an API key (preset questions), per-session and daily question limits.

## Mode 2: company research (US, lite)
Pick **Company research (US, lite)** in the sidebar, search a US public company by name or ticker,
and get annual financials from **SEC EDGAR** (official, free) with ratios, a comparison of up to
3 companies you choose, an illustrative DCF, rule-based SWOT findings, a downloadable report
(Markdown or HTML) and plain-English questions on the same validated SQL pipeline.
Every number has a "How was this found?" expander (formula, inputs, filing link, SQL).

- **Not investment advice.** Research only; the screen says so permanently and shows data dates.
- **DCF in two sentences:** free cash flow is grown for 5 years at a rate you choose, plus a
  terminal value, discounted at a rate you choose (an assumption, not a fact), minus net debt,
  divided by diluted shares. It is refused when free cash flow is not positive or terminal growth is not below the discount rate.
- **Limits:** US companies only; annual 10-K data only; no prices, no price forecasts, no
  scenarios; companies report items differently, and missing items are shown as missing, never
  estimated (banks, for example, lack gross profit and capex). Five saved snapshots work without
  internet and as a fallback. Details: [finance methods](docs/finance_methods.md),
  [data sources](docs/data_sources.md), [accuracy check](docs/finance_validation.md).
- **Revenue** follows each company's own headline revenue tag (for example `Revenues`), so
  companies that tag revenue differently are still read the way they report it.

## How it works
```mermaid
flowchart LR
    A[Upload CSV / Excel] --> B[Clean + report]
    B --> C[Profile columns]
    C --> D[KPIs]
    C --> E[Trends]
    C --> F[Anomalies]
    C --> G[Forecast]
    B --> H[(DuckDB)]
    Q[Question in English] --> L[LLM writes ONE SQL SELECT]
    L --> S{SQL guard}
    S -- valid --> H
    S -- rejected --> X[Refuse, show reason]
    H --> R[Verified result table]
    R --> N[LLM explains the result]
    N --> GC{Grounding check}
    GC -- every number is in the result --> OUT[Answer + SQL shown]
    GC -- fails --> T[Summary written by code]
    T --> OUT
    D & E & F & G --> I[Insights, grounded the same way]
```

Mode 2 (company research) uses the same engine and the same rule:
```mermaid
flowchart LR
    U[Company name or ticker] --> E[EDGAR client: user agent, rate limit, retries, disk cache]
    E -- unreachable or over the live limit --> SN[Saved snapshot]
    E --> NM[Normalize XBRL: tag fallbacks, annual only, latest filing wins]
    SN --> NM
    NM --> LG[(Long table with provenance)]
    NM --> WD[(Wide annual table = table data)]
    WD --> RT[Ratios, compare, DCF, SWOT in Python and SQL]
    WD --> NQ[Same validated question pipeline]
    RT --> RP[Report: AI words verified findings only, grounding check]
```

**The LLM never calculates.** pandas, statsmodels and DuckDB compute everything. The LLM does
two things only: translate a question into one read-only `SELECT` that our code validates (single
statement, allowed table and columns, row limit, timeout, memory limit), and explain the verified
result. A grounding check in code rejects any explanation that contains a number not in the
result. Your rows are not sent to the AI, only column names, types, a few category values and the
small result table. Details: [docs/architecture.md](docs/architecture.md), [docs/methods.md](docs/methods.md).

## Limits and evaluation
- Question accuracy was measured **once**, on **36 questions** about the two **synthetic** sample
  datasets with Gemini (`gemini-3.5-flash-lite`): **34 of 36 correct (94%)**, 0 grounding failures.
  The two misses had a guard bug that was fixed afterwards and checked on those two questions only;
  there was no full re-run. One run on synthetic data is not proof of accuracy on your data.
  See [docs/evaluation.md](docs/evaluation.md).
- AI answers can be wrong even when the SQL is valid (for example a misread question). Check the SQL shown.
- Anomaly detection is strict to avoid false alarms, so small problems can be missed.
- Forecasts with under two years of data do not model the yearly season. Forecasts are estimates, not guarantees.
- Public demo limits: 5 MB and 50,000 rows per upload. Local default: 20 MB, 200,000 rows.
- Full list of methods and limits: [docs/methods.md](docs/methods.md).

## Run it locally (Windows)
Requires Python 3.12 or 3.13 (CI tests both; choose **3.12** on Streamlit Community Cloud).
```powershell
git clone https://github.com/adamgobran/ai_business_finance_analyst.git
cd ai_business_finance_analyst
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app/main.py
```
The app opens at http://localhost:8501 and works without any key (demo mode, preset questions).

For AI questions, get a free key at https://aistudio.google.com/apikey, copy `.env.example` to
`.env` and paste it after `GEMINI_API_KEY=`. `.env` is git-ignored; never commit it.

| Setting | Default | Meaning |
|---|---|---|
| `GEMINI_API_KEY` | none | Without it the app runs in demo mode |
| `LLM_MODEL` | `gemini-3.5-flash-lite` | Gemini model |
| `QUESTIONS_PER_SESSION` | 15 | AI questions per browser session |
| `DAILY_QUESTION_LIMIT` | 200 | AI questions per day, whole app |
| `SEC_USER_AGENT` | none | "Name contact@email" sent to the SEC; without it Mode 2 uses saved snapshots only |
| `LIVE_COMPANIES_PER_SESSION` | 3 | Public mode: distinct companies one session may fetch live |
| `DEMO_PUBLIC` | off | `1` = public demo mode (5 MB / 50,000 rows, privacy notice, ignores `.env`) |

Checks: `pytest` and `ruff check .` (tests never call the AI). Regenerate sample data:
`python scripts/make_sample_data.py`. Re-measure accuracy: `python scripts/eval_nlq.py`.

## Deploy
Free hosting on Streamlit Community Cloud, entry point `app/main.py`, key stored as a secret.
Click-by-click steps: [docs/deployment.md](docs/deployment.md).

## Demo
Captioned walkthrough (about 2 minutes, recorded in public demo mode: no API key, sample data and
saved snapshots only). [Watch the MP4](docs/demo/demo.mp4).

![Demo](docs/demo/demo.gif)

Regenerate: `python scripts/record_demo.py` (needs `requirements-dev.txt` and ffmpeg).

## Screenshots
Retail sample dataset (synthetic), demo mode.

| | |
|---|---|
| ![Overview](docs/screenshots/overview.png) | ![KPIs](docs/screenshots/kpis.png) |
| ![Anomalies](docs/screenshots/anomalies.png) | ![Forecast](docs/screenshots/forecast.png) |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Ask your data](docs/screenshots/ask_your_data.png) |

Regenerate: see `scripts/take_screenshots.py` (needs `requirements-dev.txt`).

### Company research
Saved snapshots (offline, no keys). Apple on the single-company tabs; Compare shows Apple against
Walmart (there is no Microsoft snapshot).

| | |
|---|---|
| ![Company overview](docs/screenshots/fin_overview.png) | ![Financials](docs/screenshots/fin_financials.png) |
| ![Ratios](docs/screenshots/fin_ratios.png) | ![Compare](docs/screenshots/fin_compare.png) |
| ![Valuation](docs/screenshots/fin_valuation.png) | ![Report](docs/screenshots/fin_report.png) |

Regenerate: `scripts/take_finance_screenshots.py`.

## Roadmap
- Mode 2 extensions: more filings (quarterly data), foreign filers, price data. Not planned yet.
- More number formats, and a persistent daily-limit counter if the app is ever scaled out.

## Not investment advice
This is an analysis tool and a portfolio project. Nothing it shows is investment, financial,
legal or tax advice. Forecasts are statistical estimates from past data and can be wrong.

## Privacy
Do not upload private or sensitive data to a public demo: files are processed in memory on a
shared server. The sample datasets are synthetic.

## Docs
[Architecture](docs/architecture.md) · [Methods](docs/methods.md) · [Finance methods](docs/finance_methods.md) · [Data sources](docs/data_sources.md) · [Finance accuracy check](docs/finance_validation.md) · [Sample data](docs/sample_data.md) · [AI evaluation](docs/evaluation.md) · [Deployment](docs/deployment.md)

## License
[MIT](LICENSE), copyright 2026 Adam Gobran.

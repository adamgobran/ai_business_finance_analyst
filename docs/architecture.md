# Architecture

## Layers
1. **UI** (`app/main.py`, Streamlit): file picker, tabs, display only. No calculations.
2. **Engine** (`src/analyst/`, pure Python, no Streamlit imports), reusable by Mode 1 (your data)
   and Mode 2 (financial research):
   - `loader.py`: read CSV/Excel, detect encoding (UTF-8 with or without BOM, cp1252, latin-1)
     and delimiter (`,` `;` tab `|`), enforce 20 MB / 200,000 rows. CSV cells are read as text
     so number formats are decided by cleaning, never guessed silently by pandas.
   - `cleaning.py`: documented cleaning rules, including per-column number format detection
     (`1,234.56` vs `1.234,56`); returns a cleaned copy plus a `CleaningReport` listing every
     change. The original is never modified.
   - `profiling.py`: role per column (date, measure, dimension, identifier, free text, flag)
     with a reason, plus stats.
   - `kpi.py`: KPIs as `TracedMetric` (name, value, definition, formula, columns, SQL).
   - `trends.py`: `aggregate()` builds the time series (with its SQL) used by the next three
     modules; `analyse_trend()` gives direction, strength, seasonality and the latest change.
   - `anomalies.py`: spikes, drops and collapsing segments as `TracedFinding`s.
   - `forecast.py`: backtested Holt-Winters forecast, shown only if it beats a naive baseline.
   - `dashboard.py`: KPI cards and chart data for a user selection, all from guarded SQL.
   - `charts.py`: Plotly figure builders; they draw numbers, they never compute them.
   - `store.py`: cleaned data in an in-memory DuckDB table `data`; `run_sql()` runs only
     validated queries, with a 10 second timeout and a 256 MB memory limit. File and network
     access are switched off in DuckDB.
   - `sql_guard.py`: allowlist validator: one `SELECT` (optionally with leading `WITH`
     common table expressions), only table `data` and its columns, known functions only,
     aliases with or without `AS`, no comments, row limit enforced.
   - `llm/`: provider interface (`generate(system, prompt)`), `GeminiProvider` (official
     `google-genai` SDK), `FakeProvider` for tests, and friendly error types.
   - `nlq.py`: question -> compact schema -> one SQL query from the LLM -> `sql_guard` ->
     DuckDB -> LLM explanation -> grounding check; demo presets.
   - `grounding.py`: checks that every number in AI text comes from the verified data.
   - `insights.py`: findings -> executive summary and linked recommendations (AI or template).
   - `usage.py`: the daily question limit.

## Mode 2 layer (`src/analyst/finance/`, UI in `app/finance_page.py`)
- `edgar_client.py`: SEC EDGAR access (User-Agent, 4 requests/s, timeout, retries with backoff,
  disk cache, friendly errors). The only place that touches the network.
- `normalize.py`: raw XBRL facts -> 18 standard annual line items with provenance.
- `store.py`: `Company` (long table + wide table with ratios), DuckDB stores (wide table as `data`,
  so `nlq.py` works unchanged), and the saved snapshots in `data/sample/edgar/`.
- `service.py`: search and load (live, else snapshot); `ratios.py`: ratios as `TracedMetric`s;
  `compare.py`, `dcf.py`, `swot.py`, `report.py`, `fmt.py`.

```mermaid
flowchart TB
    UI[app/main.py: mode switch] --> FP[app/finance_page.py]
    FP --> SV[service.py: search + load]
    SV --> EC[edgar_client.py] --> SEC[(SEC EDGAR)]
    SV --> SS[(data/sample/edgar snapshots)]
    SV --> NM[normalize.py] --> ST[store.py: long + wide tables]
    ST --> DB[(DuckDB table data)]
    ST --> RA[ratios, compare, dcf, swot]
    RA --> RP[report.py]
    DB --> NLQ[nlq.py + sql_guard + grounding: unchanged]
```

## Data flow
```
file -> loader -> raw DataFrame -> cleaning -> cleaned DataFrame + CleaningReport
                                                  |-> profiling -> column roles
                                                  |-> kpi (pandas value + SQL)
                                                  |-> trends.aggregate -> trends / anomalies / forecast
                                                  |-> store (DuckDB) -> sql_guard -> SQL check, dashboard
```
Every KPI is computed twice: once in pandas, once by its own SQL through `sql_guard` and DuckDB.
Every anomaly finding carries SQL that reproduces its observed value, and every time series
carries the SQL that rebuilds it. Tests check that the SQL and pandas agree.

## Tests
- Unit tests per module in `tests/`, using the sample data as ground truth
  (see [sample_data.md](sample_data.md)).
- `tests/test_app.py` runs the real Streamlit app headless with `streamlit.testing.v1.AppTest`:
  both samples, a dashboard selection, and CSV and Excel uploads.
- `tests/test_app_finance.py` does the same for Mode 2 with the saved snapshots. Tests never use
  the network (a fixture blocks it; tests marked `live` are skipped unless `pytest --live`).

## The rule: the LLM never calculates
Python, pandas and DuckDB compute every number. The LLM only:
1. translate a question into ONE read-only SQL `SELECT`, which `sql_guard` must accept;
2. explain the verified result returned by DuckDB.

It never produces numbers of its own, and the UI always shows the SQL that was run. A
grounding check in code rejects any explanation with a number that is not in the result.
Anomaly and trend descriptions are fixed templates filled with computed numbers, not LLM text.

# Architecture

## Layers
1. **UI** (`app/main.py`, Streamlit): file picker, tabs, display only. No calculations.
2. **Engine** (`src/analyst/`, pure Python, no Streamlit imports), reusable by Mode 1 (your data)
   and Mode 2 (financial research):
   - `loader.py`: read CSV/Excel, detect encoding and delimiter, enforce 20 MB / 200,000 rows.
   - `cleaning.py`: documented cleaning rules; returns a cleaned copy plus a `CleaningReport`
     listing every change. The original is never modified.
   - `profiling.py`: role per column (date, measure, dimension, identifier, free text, flag)
     with a reason, plus stats.
   - `kpi.py`: KPIs as `TracedMetric` (name, value, definition, formula, columns, SQL).
   - `store.py`: cleaned data in an in-memory DuckDB table `data`; `run_sql()` runs only
     validated queries. File and network access are switched off in DuckDB.
   - `sql_guard.py`: allowlist validator: one `SELECT`, only table `data` and its columns,
     known functions only, no comments, row limit enforced.

## Data flow
```
file -> loader -> raw DataFrame -> cleaning -> cleaned DataFrame + CleaningReport
                                                  |-> profiling -> column roles
                                                  |-> kpi (pandas value + SQL)
                                                  |-> store (DuckDB) -> sql_guard -> SQL check
```
Every KPI is computed twice: once in pandas, once by its own SQL through `sql_guard` and DuckDB.
The UI shows the SQL and whether both values agree. Tests check this for every KPI.

## The rule: the LLM never calculates
Python, pandas and DuckDB compute every number. In later stages the LLM will only:
1. translate a question into ONE read-only SQL `SELECT`, which `sql_guard` must accept;
2. explain the verified result returned by DuckDB.

It never produces numbers of its own, and the UI always shows the SQL that was run.

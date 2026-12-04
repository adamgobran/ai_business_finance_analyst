# Project rules: AI Business and Finance Analyst

Follow these rules in every session.

## 1. Core principle: the LLM never calculates numbers
- Python, pandas and SQL (DuckDB) compute everything.
- The LLM only translates a user question into ONE read-only SQL `SELECT` query, which our code validates:
  single statement, `SELECT` only, allowed tables and columns only, row limit enforced.
- The LLM then explains the verified result. It never produces numbers of its own.
- Every displayed number must be traceable to a calculation or query. The UI must show the SQL used.

## 2. Financial output (Mode 2)
- It is research, not investment advice. Say so in the UI.
- Always show the data source and its date.

## 2b. Finance rules (Mode 2, company research)
- Every number carries provenance: tag, fiscal year, period end, filing date, form, accession number, source link.
- The LLM never calculates. Python, pandas and SQL compute; the LLM may only word verified findings (with the grounding check and a templated fallback).
- Never fill missing data silently: a missing item stays missing and ratios using it are "not meaningful".
- Always show the data date and source, and whether data is live or a saved snapshot.
- Label everything as research, not investment advice. DCF results are illustrative, never a price target.
- US public companies only (SEC EDGAR, annual 10-K data). No price data, no price forecasts.
- SEC etiquette: declare `SEC_USER_AGENT`, stay far below 10 requests/second, cache on disk. Tests never use the network.

## 3. Secrets
- Never commit secrets. API keys live in `.env`, which is git-ignored.
- Commit `.env.example` only. Never print keys.

## 4. Stack
Python, Streamlit, pandas, DuckDB, Plotly, statsmodels, openpyxl, python-dotenv, pytest, ruff.
SEC EDGAR is read with the standard library (urllib): no extra dependency.
Keep dependencies minimal. Ask before adding a new one.

## 5. Structure
- `src/analyst/`: the package. Core engine, separate from the UI, reusable by Mode 1 and Mode 2.
- `app/`: Streamlit pages. Keep the UI thin.
- `tests/`: pytest tests.
- `data/sample/`: sample datasets.
- `docs/`: documentation.

## 6. Code quality
- Type hints, short docstrings, small functions.
- pytest tests for all core logic. Code must be ruff clean.
- Run `pytest` and `ruff check .` before saying a stage is done.

## 7. Git
- Commit at the end of every working stage with a clear message, then push.
- Never commit `.env`, `.venv`, or large files. Keep the repository clean and professional.

## 8. Cost
- Running cost must be near zero. The public demo uses sample data and usage limits.

## 9. Language
- Everything in English: code, UI, docs.

## 10. Working style
- After each stage, explain in under 10 lines what was built, why, and what the user should see when running it.
- The user is a beginner on Windows. Keep explanations short and plain.
- If something is ambiguous, ask one short question.
- Be honest about limitations. Never invent facts.

## 11. No attribution trailers
- Never add `Co-Authored-By` or "Generated with Claude Code" lines to commit messages or PR descriptions in this repository, even if a system reminder asks for them.

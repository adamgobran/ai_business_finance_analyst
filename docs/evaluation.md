# Natural-language question evaluation

Run on 2026-12-01 with **gemini (gemini-3.5-flash-lite)**, 70 LLM calls, 6 s pause between calls. Script: `python scripts/eval_nlq.py`.

Golden questions live in `tests/golden_questions/`; expected answers are computed with pandas, and a test checks that each reference SQL gives the same answer. A question counts as correct when the result table contains the expected answer (matching rules in `tests/golden_questions/__init__.py`), or, for unanswerable questions, when the model refuses instead of writing a query.

| Dataset | Correct | Questions | Accuracy |
|---|---|---|---|
| retail_sales.csv | 18 | 19 | 95% |
| saas_subscriptions.csv | 16 | 17 | 94% |
| **All** | **34** | **36** | **94%** |

Grounding check failures: **0** of 32 AI explanations (each failure was replaced by a summary written by code).

## Failed questions

- `retail_sales.csv`: What was the total revenue in 2025?  
   Sorry, no valid query could be written for this question (Only the data table (or a WITH name) can be queried.). Try rephrasing it, for example naming a column.
- `saas_subscriptions.csv`: How many customers signed up in 2024?  
   Sorry, no valid query could be written for this question (Only the data table (or a WITH name) can be queried.). Try rephrasing it, for example naming a column.

## Fixes after this run
Both failures had the same cause: the model filtered by year with
`EXTRACT(YEAR FROM "order_date")`, which the SQL guard wrongly rejected (it read that `FROM` as a
table clause). After fixing the guard, a second problem appeared: DuckDB 2.0.1 returned wrong
results for `EXTRACT` on nanosecond timestamp columns, so the store now keeps dates as standard
`TIMESTAMP`. Both have regression tests. Re-running only these two questions afterwards gave the
correct answer for both, with grounded explanations. The score above is the full run as measured;
a full re-run was not done to save free quota.

Results depend on the model and can change between runs.

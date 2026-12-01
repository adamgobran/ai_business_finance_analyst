# Methods

How each analysis works, the thresholds it uses, and what it cannot do. No LLM is involved in
any of this: every number comes from pandas, statsmodels or DuckDB SQL, and the text around
the numbers comes from fixed templates.

## Number formats (cleaning)
- Text columns that are at least 95% numbers become numeric. Currency symbols ($ € £ ¥) and
  spaces are removed first.
- Two formats are recognised: `1,234.56` (decimal point) and `1.234,56` (decimal comma).
  For each column, the app counts how many values fit only one format: `0.5` and `1,234.56`
  only fit decimal point; `1,5` and `1.234,56` only fit decimal comma. The format with more
  such values wins.
- If every value fits both formats (for example only `1.234` and `2.500`), the format used by
  the other columns of the same file is chosen; if there are none, decimal point is used.
- The chosen format, and why, is written to the cleaning report for every numeric column.
- **Limits:** other styles (Swiss `1'234.50`, Indian `1,23,456`, numbers in brackets for
  negatives, percent signs) are not recognised and are reported as unreadable.

## Time series (shared by trends, anomalies and forecast)
- The main measure is summed per period (or rows are counted). Periods with no rows count as 0.
- Weeks run Monday to Sunday. Months are calendar months.
- An incomplete first or last period (data starts or ends part way through it) is dropped, and
  the app says so. This assumes the data is recorded every day.
- The SQL shown with each chart reproduces the series (periods with no rows do not appear in
  the SQL result).

## Trends
- **Time grain:** day if the data covers up to 92 days, week up to 2 years, month beyond.
- **Direction and strength:** an ordinary least squares line through the series. The trend
  counts only if its p-value is below 0.05; otherwise it is reported as "no significant trend".
  Strength comes from R²: 0.5 or more is strong, 0.2 or more moderate, else weak.
- **Seasonality:** the autocorrelation of the detrended series at one cycle (7 days, 52 weeks or
  12 months). 0.3 or more counts as seasonal. It needs at least two full cycles of data,
  otherwise the check is skipped and the app says why.
- **Period over period:** the last complete period compared with the one before.
- **Limits:** a straight line is a simple summary; curved growth or a level shift is not
  described well. Seasonality is checked at one cycle length only.

## Anomalies
**Single periods (spikes and drops).**
- **Grain:** the finest of day or week that has at least 10 rows per period on average (so
  counts are not too noisy); sparse data uses the trend grain.
- **Expected value:** the median of the 7 days (or 4 weeks, or 3 months) before and after the
  period, not counting the period itself.
- **Score:** the gap between the value and the expected value, on a log scale when all values
  are 0 or more (zeros are floored at 1% of the median), divided by a robust spread:
  1.4826 × the median absolute deviation (MAD) of all gaps in the series.
- **Threshold:** |score| of 5 or more. This is strict on purpose: on two years of daily data a
  lower threshold such as 3.5 flags several ordinary days by chance.

**Segments (for example a region that collapses).**
- For each dimension with 2 to 20 values, each segment's share of the total is computed per
  period (week for up to 2 years of data, else month). Shares remove the overall trend and
  seasonality, so only changes specific to that segment stand out.
- The share is scored the same way. A finding needs a score of -5 or less **and** a share at
  least 50% below the segment's usual share. Consecutive flagged periods are merged.
- Segments with a usual share below 10% are skipped: their share per period is too noisy.

**Every finding** shows the observed value, the expected value, the method, the threshold and
the SQL that reproduces the observed value (checked by the SQL guard).

**Limits:** the strict threshold can miss smaller real problems. Regular seasonal peaks can be
flagged when only monthly data is available. Segments under 10% share are not checked. Only
drops are reported for segments, not segment spikes.

## Forecast
- **Grain:** monthly when there are at least 18 months of data, otherwise the trend grain. The
  user can choose day, week or month.
- **Model:** statsmodels exponential smoothing in state space form (ETS, additive errors):
  Holt-Winters with a damped trend and a seasonal cycle when the training data has at least two
  full cycles; otherwise Holt with a damped trend; simple exponential smoothing as a fallback if
  fitting fails.
- **Backtest:** the last 14 days, 8 weeks or 6 months are held back. The model is fitted on the
  rest and its error is measured as MAPE (mean absolute percentage error, periods with an actual
  value of 0 are skipped).
- **Naive baseline:** repeat the last value before the test period.
- **Decision:** the forecast is shown only if the model's MAPE is lower than the baseline's.
  Otherwise the app says clearly that no reliable forecast could be made and gives both errors.
- **Refusals:** fewer than 12 + test periods (26 days, 20 weeks or 18 months), a constant
  series, or test periods that are all 0.
- **Interval:** the band is the model's 95% prediction interval, floored at 0 for data that is
  never negative.
- **Limits:** with less than two full years the yearly pattern is not modelled, so a forecast
  made right after a December peak can be too high for January. The interval assumes the model
  is right; real uncertainty is larger. The naive baseline does not include a seasonal naive.

## Dashboard
All dashboard numbers (KPI cards, chart data) are the result of SQL queries run through the
SQL guard and DuckDB. The SQL for the current selection is shown under the charts.

## Query safety
Every query passes the SQL guard (one read-only `SELECT` or `WITH ... SELECT`, known table and
columns, allowed functions, row limit of 1,000). DuckDB runs it with no file or network access,
a 256 MB memory limit and a 10 second timeout; a query that breaks a limit is stopped with a
plain-English message.

## Questions in plain English ("Ask your data")
**Why the LLM never calculates.** Language models can misread, round or invent numbers. So
the model only writes a query; DuckDB computes the answer; the model then only puts that
verified answer into words, and code checks the words.

**Steps.**
1. **Schema.** The model gets a compact JSON description: table `data`, each column's name,
   type and role, and for category columns (dimension or flag) up to 15 distinct values, each
   cut to 40 characters. No rows are sent.
2. **SQL.** The model must reply with JSON only: `{"sql": "SELECT ..."}`, or
   `{"unanswerable": "reason"}` when the columns cannot answer the question. The question is
   sent JSON-encoded, and the instructions say that text inside the data or the question is
   never an instruction (prompt-injection defence).
3. **Validation and run.** The query passes the SQL guard and runs with the timeout and row
   limit (see Query safety). If the reply is not valid JSON, fails the guard, or fails in
   DuckDB, the error is sent back to the model **once**. A second failure stops with a friendly
   message. Even a malicious query cannot run: the guard and DuckDB settings reject it.
4. **Explanation.** The model gets only the question, the SQL and the result table (first 30
   rows and 10 columns) and writes at most 3 sentences.
5. **Grounding check (code).** Every number in the explanation must be:
   - in the result table (or the question, the SQL, or the row count), after correct rounding
     to the decimals it is written with (`1,234,567.89` may be written `1.2 million` or
     `1,234,568`, but not `1,234,567`);
   - or, for percentages only, a value x 100, a ratio or a change between two values of the
     same column, or a value's share of its column total;
   - dates written as `YYYY-MM-DD` must be in the table, and years, months and days of those
     dates are allowed as plain numbers.
   If any number fails, the AI text is discarded and a summary written by code from the result
   table is shown, with a notice naming the unsupported numbers.
6. The UI shows the explanation, the result table, a chart when the result has a label or date
   column and one number column, and an expander with the exact SQL that ran, the grounding
   status and which provider answered.

**Limits of the grounding check.** It checks numbers, not words: "revenue fell" when it rose
passes if the numbers are right. Percentages are matched against all value pairs in a column,
so with many values a wrong percentage can match by chance. Numbers written as words ("three")
are not checked. It cannot tell if the query answered a different question than the one asked;
that is why the SQL is always shown and why accuracy is measured (`docs/evaluation.md`).

**Cost and abuse controls.** Questions up to 300 characters; 15 AI questions per session
(`QUESTIONS_PER_SESSION`); a daily limit for the whole app (`DAILY_QUESTION_LIMIT`, default
200, counted per app process and reset at restart); identical questions on the same data are
answered from a cache. When there is no key or a limit or the provider's rate limit is hit,
the app runs in **demo mode**: preset questions with pre-validated SQL
(`data/sample/demo_questions.json`, tested against the pandas answers) and a summary written by
code.

## Insights
Input: the verified findings only (up to 8 checked KPIs, the trend, up to 5 anomalies, the
forecast result), each with an id (K1, T1, A1, F1) and its template text. The model returns a
2 to 4 sentence summary and 3 to 5 recommendations, each tied to a finding id. Replies with
unknown ids, fewer than 3 recommendations, invalid JSON, or numbers that fail the grounding
check (against the numbers in the findings) are replaced by a deterministic summary and
recommendations written by code from the same findings. The same happens when there is no key.

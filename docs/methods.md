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

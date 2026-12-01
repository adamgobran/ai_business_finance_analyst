"""Trends: aggregate a measure over time, then fit a line, check seasonality and compare periods.

Also holds `aggregate()`, the time series that anomalies and forecasts are built on.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
import statsmodels.api as sm
from statsmodels.tsa.stattools import acf

from analyst.kpi import q

GRAINS = ("day", "week", "month")
PERIOD_FREQ = {"day": "D", "week": "W-SUN", "month": "M"}  # week = Monday to Sunday
START_FREQ = {"day": "D", "week": "W-MON", "month": "MS"}
SEASON = {"day": 7, "week": 52, "month": 12}  # periods in one weekly / yearly cycle
P_VALUE = 0.05
SEASONAL_ACF = 0.3
MIN_PERIODS = 4


class AnalysisError(ValueError):
    """The analysis cannot run on this data; the message says why in plain English."""


@dataclass
class TimeSeries:
    """A measure summed per period, plus the SQL that reproduces it."""

    date_col: str
    measure: str | None  # None means "number of rows"
    grain: str
    values: pd.Series  # index = period start; periods with no rows are 0
    sql: str
    notes: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        """Name of what is being summed."""
        return self.measure or "number of rows"


@dataclass
class Seasonality:
    """Result of the autocorrelation check at one seasonal lag."""

    checked: bool
    seasonal: bool
    lag: int
    autocorrelation: float | None
    message: str


@dataclass
class PeriodChange:
    """Last complete period compared with the one before."""

    period: pd.Timestamp
    value: float
    previous_period: pd.Timestamp
    previous_value: float
    change_pct: float | None  # None when the previous value is 0


@dataclass
class TrendResult:
    """Direction and strength of a linear trend, seasonality and the latest change."""

    series: TimeSeries
    direction: str  # up | down | flat
    strength: str  # strong | moderate | weak | none
    slope: float  # change per period
    slope_pct: float  # slope as % of the average period
    p_value: float
    r_squared: float
    seasonality: Seasonality
    change: PeriodChange
    summary: str


def measure_sql(measure: str | None) -> str:
    """SQL aggregate for a measure (sum) or for a row count."""
    return f"COALESCE(SUM({q(measure)}), 0)" if measure else "COUNT(*)"


def ts_literal(t: pd.Timestamp) -> str:
    """A timestamp as a SQL literal."""
    return f"TIMESTAMP '{t:%Y-%m-%d}'"


def period_end(start: pd.Timestamp, grain: str) -> pd.Timestamp:
    """First day after the period that starts at `start`."""
    return start + {"day": pd.Timedelta(days=1), "week": pd.Timedelta(days=7),
                    "month": pd.DateOffset(months=1)}[grain]


def choose_grain(dates: pd.Series) -> str:
    """Day for up to ~3 months of data, week for up to 2 years, month beyond."""
    span = (dates.max() - dates.min()).days
    return "day" if span <= 92 else "week" if span <= 731 else "month"


def fmt_period(t: pd.Timestamp, grain: str) -> str:
    """'2024-08-14', 'week of 2024-08-12' or 'Aug 2024'."""
    return {"day": f"{t:%Y-%m-%d}", "week": f"week of {t:%Y-%m-%d}", "month": f"{t:%b %Y}"}[grain]


def period_sums(df: pd.DataFrame, date_col: str, measure: str | None,
                grain: str) -> pd.Series:
    """Sum of `measure` (or row count) per period start, only for periods that have rows."""
    dates = df[date_col].dropna()
    starts = dates.dt.to_period(PERIOD_FREQ[grain]).dt.start_time
    rows = df.loc[dates.index]
    vals = (rows[measure] if measure else pd.Series(1.0, index=rows.index)).astype(float)
    return vals.groupby(starts).sum()


def aggregate(df: pd.DataFrame, date_col: str | None, measure: str | None = None,
              grain: str | None = None) -> TimeSeries:
    """Sum `measure` (or count rows) per period, keeping only complete periods."""
    if not date_col or date_col not in df.columns:
        raise AnalysisError("This table has no date column, so there is no time series.")
    if measure is not None and measure not in df.columns:
        raise AnalysisError(f"Column '{measure}' not found.")
    dates = df[date_col].dropna()
    if dates.empty:
        raise AnalysisError(f"Column '{date_col}' has no dates.")
    grain = grain or choose_grain(dates)
    sums = period_sums(df, date_col, measure, grain)
    full = pd.date_range(sums.index.min(), sums.index.max(), freq=START_FREQ[grain])
    series = sums.reindex(full, fill_value=0.0)
    notes = []
    if dates.min().normalize() > series.index[0]:
        notes.append(f"Dropped the incomplete first period ({fmt_period(series.index[0], grain)})"
                     ": the data starts part way through it.")
        series = series.iloc[1:]
    if len(series) and dates.max().normalize() < period_end(series.index[-1], grain) \
            - pd.Timedelta(days=1):
        notes.append(f"Dropped the incomplete last period ({fmt_period(series.index[-1], grain)})"
                     ": the data ends part way through it.")
        series = series.iloc[:-1]
    if series.empty:
        raise AnalysisError("There is not even one complete period of data.")
    series.index.name = "period"
    start, end = series.index[0], period_end(series.index[-1], grain)
    sql = (f"SELECT date_trunc('{grain}', {q(date_col)}) AS period, {measure_sql(measure)} AS value"
           f"\nFROM data\nWHERE {q(date_col)} >= {ts_literal(start)} "
           f"AND {q(date_col)} < {ts_literal(end)}\nGROUP BY 1\nORDER BY 1")
    return TimeSeries(date_col, measure, grain, series, sql, notes)


def analyse_trend(df: pd.DataFrame, date_col: str | None, measure: str | None = None,
                  grain: str | None = None) -> TrendResult:
    """Fit a straight line through the series and describe it in plain English."""
    ts = aggregate(df, date_col, measure, grain)
    y = ts.values.to_numpy(dtype=float)
    if len(y) < MIN_PERIODS:
        raise AnalysisError(f"Only {len(y)} complete {ts.grain}(s) of data. A trend needs at "
                            f"least {MIN_PERIODS}.")
    x = np.arange(len(y), dtype=float)
    if np.ptp(y) == 0:
        slope, p_value, r2 = 0.0, 1.0, 0.0
    else:
        fit = sm.OLS(y, sm.add_constant(x)).fit()
        slope, p_value, r2 = float(fit.params[1]), float(fit.pvalues[1]), float(fit.rsquared)
    mean = float(y.mean())
    slope_pct = 100 * slope / abs(mean) if mean else 0.0
    if p_value >= P_VALUE:
        direction, strength = "flat", "none"
    else:
        direction = "up" if slope > 0 else "down"
        strength = "strong" if r2 >= 0.5 else "moderate" if r2 >= 0.2 else "weak"
    season = check_seasonality(y - (y.mean() + slope * (x - x.mean())), ts.grain)
    change = _last_change(ts)
    return TrendResult(ts, direction, strength, slope, slope_pct, p_value, r2, season, change,
                       _summary(ts, direction, strength, slope, slope_pct, p_value, r2))


def check_seasonality(detrended: np.ndarray, grain: str) -> Seasonality:
    """Autocorrelation at one cycle (7 days, 52 weeks or 12 months) of the detrended series."""
    lag = SEASON[grain]
    cycle = {"day": "weekly", "week": "yearly", "month": "yearly"}[grain]
    if len(detrended) < 2 * lag:
        return Seasonality(False, False, lag, None,
                           f"Not checked: a {cycle} pattern needs at least {2 * lag} {grain}s "
                           f"of data, there are {len(detrended)}.")
    if np.ptp(detrended) == 0:
        return Seasonality(True, False, lag, 0.0, "No variation, so no seasonal pattern.")
    r = float(acf(detrended, nlags=lag, fft=True)[lag])
    seasonal = r >= SEASONAL_ACF
    word = "A" if seasonal else "No clear"
    return Seasonality(True, seasonal, lag, r,
                       f"{word} {cycle} pattern: values {lag} {grain}s apart have an "
                       f"autocorrelation of {r:.2f} (threshold {SEASONAL_ACF}).")


def _last_change(ts: TimeSeries) -> PeriodChange:
    v = ts.values
    if len(v) < 2:
        raise AnalysisError("Need at least two complete periods to compare.")
    cur, prev = float(v.iloc[-1]), float(v.iloc[-2])
    pct = 100 * (cur - prev) / abs(prev) if prev else None
    return PeriodChange(v.index[-1], cur, v.index[-2], prev, pct)


def _summary(ts: TimeSeries, direction: str, strength: str, slope: float, slope_pct: float,
             p_value: float, r2: float) -> str:
    label = ts.label
    if direction == "flat":
        return (f"No statistically significant trend in {label} per {ts.grain} "
                f"(p-value {p_value:.2f}, needs to be below {P_VALUE}).")
    return (f"{label.capitalize()} per {ts.grain} has a {strength} {direction}ward trend: "
            f"{slope:+,.2f} per {ts.grain} on average ({slope_pct:+.2f}% of the average "
            f"{ts.grain}), R² {r2:.2f}, p-value {p_value:.3g}.")

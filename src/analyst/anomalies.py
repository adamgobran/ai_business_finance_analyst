"""Anomalies: unusual periods in a time series, and segments whose share collapses.

Method (no LLM): each period is compared with the median of its neighbours (a centred window,
the period itself excluded). The gap, on a log scale for positive data, is divided by a robust
spread (1.4826 x the median absolute deviation of all gaps). Each finding carries the SQL that
reproduces its observed value, checked by sql_guard.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from analyst.cleaning import UNKNOWN
from analyst.kpi import q
from analyst.sql_guard import validate
from analyst.trends import (
    AnalysisError,
    TimeSeries,
    aggregate,
    choose_grain,
    measure_sql,
    period_end,
    period_sums,
    ts_literal,
)

WINDOW = {"day": 7, "week": 4, "month": 3}  # neighbours on each side
THRESHOLD = 5.0  # robust score; strict on purpose, to keep false alarms rare
SEGMENT_MIN_DROP = 0.5  # a segment's share must also fall by at least 50%
MAX_SEGMENTS = 20
MIN_SEGMENT_SHARE = 0.10  # smaller segments are too noisy per period to judge
MIN_ROWS_PER_PERIOD = 10
MIN_PERIODS = 8
MAD_SCALE = 1.4826  # makes the MAD comparable to a standard deviation for normal data


@dataclass
class TracedFinding:
    """One anomaly with everything needed to check it."""

    kind: str  # spike | drop | segment drop
    description: str
    when: str
    start: pd.Timestamp
    end: pd.Timestamp  # first day after the finding
    segment: str | None
    observed: float
    expected: float
    score: float
    method: str
    threshold: str
    sql: str


@dataclass
class AnomalyResult:
    """All findings for one measure, plus the series they were found in."""

    series: TimeSeries
    findings: list[TracedFinding]
    segment_grain: str | None


def fmt_num(x: float) -> str:
    """1,234 for whole numbers, 1,234.56 otherwise."""
    return f"{x:,.0f}" if float(x).is_integer() else f"{x:,.2f}"


def robust_scores(values: pd.Series, k: int) -> tuple[pd.Series, pd.Series, bool]:
    """Return (score, expected, log scale used) per period.

    Expected = median of the k periods on each side. Log scale is used when all values are
    >= 0 (zeros are floored at 1% of the median); otherwise the raw values are used.
    """
    v = values.to_numpy(dtype=float)
    med = float(np.median(v)) if len(v) else 0.0
    use_log = len(v) > 0 and v.min() >= 0 and med > 0
    y = np.log(np.maximum(v, 0.01 * med)) if use_log else v
    centre = np.array([np.median(np.r_[y[max(0, i - k):i], y[i + 1:i + 1 + k]])
                       for i in range(len(y))])
    gap = y - centre
    scale = MAD_SCALE * float(np.median(np.abs(gap - np.median(gap))))
    with np.errstate(divide="ignore", invalid="ignore"):
        score = np.where(gap == 0, 0.0, gap / scale if scale > 0 else np.sign(gap) * np.inf)
    expected = np.exp(centre) if use_log else centre
    return pd.Series(score, values.index), pd.Series(expected, values.index), use_log


def anomaly_grain(df: pd.DataFrame, date_col: str) -> str:
    """Finest grain with at least 10 rows per period on average (and at most 900 periods).

    Sparse data falls back to the trend grain (day, week or month by date range)."""
    dates = df[date_col].dropna()
    days = max((dates.max() - dates.min()).days + 1, 1)
    for grain, n in (("day", days), ("week", days / 7)):
        if len(dates) / n >= MIN_ROWS_PER_PERIOD and n <= 900:
            return grain
    return choose_grain(dates)


def detect_anomalies(df: pd.DataFrame, date_col: str | None, measure: str | None = None,
                     dimensions: list[str] | None = None) -> AnomalyResult:
    """Find unusual periods and collapsing segments for `measure` (or the row count)."""
    if not date_col:
        raise AnalysisError("This table has no date column, so anomalies over time cannot be "
                            "checked.")
    ts = aggregate(df, date_col, measure, anomaly_grain(df, date_col))
    if len(ts.values) < MIN_PERIODS:
        raise AnalysisError(f"Only {len(ts.values)} complete {ts.grain}(s) of data. Anomaly "
                            f"detection needs at least {MIN_PERIODS}.")
    findings = _point_findings(df, ts)
    seg_grain = choose_grain(df[date_col].dropna())
    for dim in dimensions or []:
        findings += _segment_findings(df, ts, dim, seg_grain)
    return AnomalyResult(ts, findings, seg_grain if dimensions else None)


def _observed_sql(df: pd.DataFrame, ts: TimeSeries, start: pd.Timestamp, end: pd.Timestamp,
                  segment: tuple[str, str] | None = None) -> str:
    d = q(ts.date_col)
    where = f"{d} >= {ts_literal(start)} AND {d} < {ts_literal(end)}"
    if segment:
        where += f" AND {q(segment[0])} = '{segment[1].replace(chr(39), chr(39) * 2)}'"
    sql = f"SELECT {measure_sql(ts.measure)} AS observed\nFROM data\nWHERE {where}"
    return validate(sql, [str(c) for c in df.columns])


def _point_findings(df: pd.DataFrame, ts: TimeSeries) -> list[TracedFinding]:
    k = WINDOW[ts.grain]
    score, expected, log = robust_scores(ts.values, k)
    out = []
    for t in score.index[score.abs() >= THRESHOLD]:
        obs, exp = float(ts.values[t]), float(expected[t])
        when = f"{t:%Y-%m-%d}" if ts.grain == "day" else f"{ts.grain} of {t:%Y-%m-%d}"
        kind = "spike" if score[t] > 0 else "drop"
        if kind == "spike" and exp > 0:
            size = f"{obs / exp:.1f} times"
        else:
            size = f"{abs(obs - exp) / abs(exp):.0%} {'above' if kind == 'spike' else 'below'}" \
                if exp else "different from"
        out.append(TracedFinding(
            kind, f"{when}: {ts.label} was {fmt_num(obs)}, {size} the usual level of "
                  f"{fmt_num(exp)} (median of the {k} {ts.grain}s before and after).",
            when, t, period_end(t, ts.grain), None, obs, exp, float(score[t]),
            f"Rolling median and MAD score on {'log ' if log else ''}"
            f"{ts.label} per {ts.grain}, window {k} {ts.grain}s each side",
            f"|score| >= {THRESHOLD}",
            _observed_sql(df, ts, t, period_end(t, ts.grain))))
    return out


def _segment_findings(df: pd.DataFrame, ts: TimeSeries, dim: str,
                      grain: str) -> list[TracedFinding]:
    """Segments of `dim` whose share of the total falls far below their own usual share."""
    values = df[dim].dropna()
    segments = [s for s in values.unique() if s != UNKNOWN]
    if not 2 <= len(segments) <= MAX_SEGMENTS:
        return []
    total = aggregate(df, ts.date_col, ts.measure, grain).values
    if len(total) < MIN_PERIODS or (total <= 0).any():
        return []
    k = WINDOW[grain]
    out = []
    for seg in sorted(map(str, segments)):
        part = df[df[dim].astype(str) == seg]
        seg_vals = period_sums(part, ts.date_col, ts.measure, grain).reindex(
            total.index, fill_value=0.0)
        share = seg_vals / total
        if share.median() < MIN_SEGMENT_SHARE:
            continue
        score, exp_share, _ = robust_scores(share, k)
        flagged = (score <= -THRESHOLD) & (share <= (1 - SEGMENT_MIN_DROP) * exp_share)
        for run in _runs(flagged):
            obs = float(seg_vals[run].sum())
            exp = float((exp_share[run] * total[run]).sum())
            start, end = run[0], period_end(run[-1], grain)
            when = f"{start:%Y-%m-%d} to {end - pd.Timedelta(days=1):%Y-%m-%d}"
            out.append(TracedFinding(
                "segment drop",
                f"{dim} = {seg}: {ts.label} fell to {fmt_num(obs)} from {when}, "
                f"{1 - obs / exp:.0%} below the {fmt_num(exp)} expected from its usual share "
                f"({exp_share[run].mean():.1%}) of the total. Its actual share was "
                f"{obs / float(total[run].sum()):.1%}.",
                when, start, end, f"{dim} = {seg}", obs, exp, float(score[run].min()),
                f"Share of total {ts.label} per {grain}; rolling median and MAD score on the "
                f"log share, window {k} {grain}s each side",
                f"score <= -{THRESHOLD} and share at least {SEGMENT_MIN_DROP:.0%} below "
                f"usual", _observed_sql(df, ts, start, end, (dim, seg))))
    return out


def _runs(flags: pd.Series) -> list[list[pd.Timestamp]]:
    """Group consecutive True periods."""
    runs: list[list[pd.Timestamp]] = []
    prev = False
    for t, f in flags.items():
        if f:
            if prev:
                runs[-1].append(t)
            else:
                runs.append([t])
        prev = bool(f)
    return runs

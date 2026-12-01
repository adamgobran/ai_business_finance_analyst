"""Heuristic KPI detection. Every KPI is computed in pandas AND carries SQL that reproduces it."""

import math
from dataclasses import dataclass

import pandas as pd

from analyst.cleaning import UNKNOWN
from analyst.profiling import ColumnProfile, by_role
from analyst.store import DataStore

MAIN_HINTS = ("revenue", "sales", "amount", "mrr", "arr", "profit", "income", "value", "total")
REVENUE_HINTS = ("revenue", "sales", "income")
COST_HINTS = ("cost", "cogs", "expense")
MAX_DIMENSIONS = 2


@dataclass
class TracedMetric:
    """A KPI value with everything needed to check it."""

    name: str
    value: float | str
    definition: str
    formula: str
    columns: list[str]
    sql: str
    kind: str = "number"  # number | percent | count | label


def q(col: str) -> str:
    """Quote a column name for SQL."""
    return '"' + col.replace('"', '""') + '"'


def main_measures(profiles: list[ColumnProfile]) -> list[str]:
    """Up to two headline measures: names like revenue/sales/mrr first, else the first measure."""
    measures = by_role(profiles, "measure")
    return [m for m in measures if any(h in m.lower() for h in MAIN_HINTS)][:2] or measures[:1]


def detect_kpis(df: pd.DataFrame, profiles: list[ColumnProfile]) -> list[TracedMetric]:
    """Pick KPIs from column roles and names and compute them."""
    measures = by_role(profiles, "measure")
    mains = main_measures(profiles)
    dates = by_role(profiles, "date")
    dims = [p.name for p in profiles if p.role == "dimension" and p.distinct >= 2]
    out: list[TracedMetric] = []
    for m in mains:
        out += [_total(df, m), _average(df, m)]
        if dates:
            out += _growth(df, m, dates[0])
        for d in dims[:MAX_DIMENSIONS]:
            out += [_rank(df, m, d, top=True), _rank(df, m, d, top=False)]
    out += _margin(df, measures)
    out += [_distinct(df, c) for c in by_role(profiles, "identifier")]
    out += [_share(df, c) for c in by_role(profiles, "flag")
            if pd.api.types.is_bool_dtype(df[c]) or pd.api.types.is_numeric_dtype(df[c])]
    return out


def verify(metric: TracedMetric, store: DataStore) -> bool:
    """Run the metric's SQL through the guarded store and compare with the pandas value."""
    result = store.run_sql(metric.sql).iloc[0, 0]
    if metric.kind == "label":
        return str(result) == str(metric.value)
    return math.isclose(float(result), float(metric.value), rel_tol=1e-9, abs_tol=1e-9)


def _total(df: pd.DataFrame, m: str) -> TracedMetric:
    return TracedMetric(f"Total {m}", float(df[m].sum()), f"Sum of {m} over all rows.",
                        f"SUM({m})", [m], f"SELECT SUM({q(m)}) FROM data")


def _average(df: pd.DataFrame, m: str) -> TracedMetric:
    return TracedMetric(f"Average {m} per row", float(df[m].mean()),
                        f"Mean of {m} per row, ignoring missing values.",
                        f"SUM({m}) / COUNT(non-missing {m})", [m],
                        f"SELECT AVG({q(m)}) FROM data")


def _growth(df: pd.DataFrame, m: str, d: str) -> list[TracedMetric]:
    last = df[d].max()
    if pd.isna(last):
        return []
    full = (last + pd.Timedelta(days=1)).day == 1
    cur = (last.to_period("M") - (0 if full else 1)).to_timestamp()
    nxt, prev = cur + pd.DateOffset(months=1), cur - pd.DateOffset(months=1)
    in_cur, in_prev = df[d].ge(cur) & df[d].lt(nxt), df[d].ge(prev) & df[d].lt(cur)
    a, b = df.loc[in_cur, m].sum(), df.loc[in_prev, m].sum()
    if not in_cur.any() or not in_prev.any() or b == 0:
        return []

    def period(start: pd.Timestamp, end: pd.Timestamp) -> str:
        return (f"SUM(CASE WHEN {q(d)} >= TIMESTAMP '{start:%Y-%m-%d}' "
                f"AND {q(d)} < TIMESTAMP '{end:%Y-%m-%d}' THEN {q(m)} END)")

    sql = (f"SELECT 100.0 * ({period(cur, nxt)} - {period(prev, cur)})\n"
           f"  / {period(prev, cur)}\nFROM data")
    return [TracedMetric(
        f"{m} growth, {cur:%b %Y} vs {prev:%b %Y}", float(100 * (a - b) / b),
        f"Change in total {m} from {prev:%B %Y} to {cur:%B %Y}, the latest complete month "
        f"by {d}.", f"100 * (SUM({m}, {cur:%b %Y}) - SUM({m}, {prev:%b %Y})) / "
        f"SUM({m}, {prev:%b %Y})", [m, d], sql, "percent")]


def _rank(df: pd.DataFrame, m: str, d: str, top: bool) -> TracedMetric:
    known = df[d].notna() & (df[d] != UNKNOWN)
    g = df[known].groupby(d)[m].sum().reset_index()
    label = g.sort_values([m, d], ascending=[not top, True]).iloc[0][d]
    word, order = ("Top", "DESC") if top else ("Bottom", "ASC")
    sql = (f"SELECT {q(d)} FROM data WHERE {q(d)} <> '{UNKNOWN}' GROUP BY {q(d)}\n"
           f"ORDER BY COALESCE(SUM({q(m)}), 0) {order}, {q(d)} ASC LIMIT 1")
    return TracedMetric(f"{word} {d} by {m}", str(label),
                        f"The {d} with the {'highest' if top else 'lowest'} total {m} "
                        f"(rows with missing {d} excluded).",
                        f"{d} with {'max' if top else 'min'} SUM({m})", [d, m], sql, "label")


def _margin(df: pd.DataFrame, measures: list[str]) -> list[TracedMetric]:
    rev = next((m for m in measures if any(h in m.lower() for h in REVENUE_HINTS)), None)
    cost = next((m for m in measures if any(h in m.lower() for h in COST_HINTS)), None)
    if not rev or not cost or df[rev].sum() == 0:
        return []
    r, c = df[rev].sum(), df[cost].sum()
    return [TracedMetric(
        "Gross margin", float(100 * (r - c) / r),
        f"Share of {rev} left after {cost}.", f"100 * (SUM({rev}) - SUM({cost})) / SUM({rev})",
        [rev, cost], f"SELECT 100.0 * (SUM({q(rev)}) - SUM({q(cost)})) / SUM({q(rev)}) FROM data",
        "percent")]


def _distinct(df: pd.DataFrame, c: str) -> TracedMetric:
    return TracedMetric(f"Distinct {c}", float(df[c].nunique()),
                        f"Number of different {c} values (missing not counted).",
                        f"COUNT(DISTINCT {c})", [c], f"SELECT COUNT(DISTINCT {q(c)}) FROM data",
                        "count")


def _share(df: pd.DataFrame, c: str) -> TracedMetric:
    return TracedMetric(f"Share of rows where {c} is true", float(100 * df[c].astype(float).mean()),
                        f"Percent of rows where {c} is true (or 1).", f"100 * AVG({c})", [c],
                        f"SELECT 100.0 * AVG(CAST({q(c)} AS DOUBLE)) FROM data", "percent")

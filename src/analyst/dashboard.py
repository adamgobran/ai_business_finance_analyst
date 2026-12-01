"""Dashboard for a user selection (measure, dimension, date range). Every number comes from SQL
run through sql_guard and DuckDB, and each query is returned so the UI can show it."""

from dataclasses import dataclass, field
from datetime import date, timedelta

import pandas as pd

from analyst.kpi import TracedMetric, q
from analyst.store import DataStore
from analyst.trends import choose_grain, measure_sql

BINS = 30
TOP_SEGMENTS = 20


@dataclass
class DashboardData:
    """KPI cards, chart data, and the SQL behind each."""

    where: str
    kpis: list[TracedMetric]
    over_time: pd.DataFrame | None = None
    by_dimension: pd.DataFrame | None = None
    histogram: pd.DataFrame | None = None
    sql: dict[str, str] = field(default_factory=dict)


def where_clause(date_col: str | None, start: date | None, end: date | None) -> str:
    """SQL filter for an inclusive date range ('TRUE' when there is no date filter)."""
    if not date_col or start is None or end is None:
        return "TRUE"
    return (f"{q(date_col)} >= TIMESTAMP '{start:%Y-%m-%d}' AND {q(date_col)} < "
            f"TIMESTAMP '{end + timedelta(days=1):%Y-%m-%d}'")


def build_dashboard(store: DataStore, measure: str | None, dimension: str | None,
                    date_col: str | None, start: date | None = None,
                    end: date | None = None) -> DashboardData:
    """Run the dashboard queries for one selection."""
    where = where_clause(date_col, start, end)
    agg = measure_sql(measure)
    label = measure or "rows"
    kpis = [_metric(store, "Rows", f"SELECT COUNT(*) FROM data WHERE {where}",
                    "Number of rows in the selection.", "COUNT(*)", [], "count")]
    if measure:
        m = q(measure)
        kpis += [
            _metric(store, f"Total {measure}", f"SELECT {agg} FROM data WHERE {where}",
                    f"Sum of {measure} in the selection.", f"SUM({measure})", [measure]),
            _metric(store, f"Average {measure}",
                    f"SELECT COALESCE(AVG({m}), 0) FROM data WHERE {where}",
                    f"Mean of {measure} per row in the selection (missing values ignored).",
                    f"AVG({measure})", [measure])]
    data = DashboardData(where, kpis)
    if date_col:
        _over_time(store, data, date_col, agg, where, start, end)
    if dimension:
        sql = (f"SELECT {q(dimension)} AS segment, {agg} AS value FROM data WHERE {where}\n"
               f"GROUP BY 1 ORDER BY 2 DESC LIMIT {TOP_SEGMENTS}")
        data.by_dimension = store.run_sql(sql).rename(columns={"value": label})
        data.sql[f"{label} by {dimension}"] = sql
    if measure:
        _histogram(store, data, measure, where)
    return data


def _metric(store: DataStore, name: str, sql: str, definition: str, formula: str,
            columns: list[str], kind: str = "number") -> TracedMetric:
    value = store.run_sql(sql).iloc[0, 0]
    return TracedMetric(name, float(value if pd.notna(value) else 0), definition, formula,
                        columns, sql, kind)


def _over_time(store: DataStore, data: DashboardData, date_col: str, agg: str, where: str,
               start: date | None, end: date | None) -> None:
    span = store.run_sql(f"SELECT MIN({q(date_col)}) AS lo, MAX({q(date_col)}) AS hi "
                         f"FROM data WHERE {where}")
    if span["lo"].isna().iloc[0]:
        return
    grain = choose_grain(pd.Series([span["lo"].iloc[0], span["hi"].iloc[0]]))
    sql = (f"SELECT date_trunc('{grain}', {q(date_col)}) AS period, {agg} AS value\n"
           f"FROM data WHERE {where} AND {q(date_col)} IS NOT NULL\nGROUP BY 1 ORDER BY 1")
    data.over_time = store.run_sql(sql)
    data.sql[f"Per {grain}"] = sql


def _histogram(store: DataStore, data: DashboardData, measure: str, where: str) -> None:
    m = q(measure)
    span = store.run_sql(f"SELECT MIN({m}) AS lo, MAX({m}) AS hi FROM data WHERE {where}")
    lo, hi = span["lo"].iloc[0], span["hi"].iloc[0]
    if pd.isna(lo):
        return
    lo, hi = float(lo), float(hi)
    width = (hi - lo) / BINS if hi > lo else 1.0
    bin_no = f"LEAST(FLOOR(({m} - {lo!r}) / {width!r}), {BINS - 1})"
    sql = (f"SELECT {lo!r} + {bin_no} * {width!r} AS bin_start, "
           f"{lo!r} + ({bin_no} + 1) * {width!r} AS bin_end, COUNT(*) AS row_count\n"
           f"FROM data WHERE {where} AND {m} IS NOT NULL\nGROUP BY 1, 2 ORDER BY 1")
    data.histogram = store.run_sql(sql)
    data.sql[f"Distribution of {measure}"] = sql

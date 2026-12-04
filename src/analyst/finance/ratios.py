"""Financial ratios as TracedMetrics: formula, inputs with provenance, and reproducing SQL.

Every ratio has one definition (numerator, denominator, scale) used three ways: pandas for the
wide table, SQL for the reproducing query, and text for the formula. A ratio is "not meaningful"
(never a made-up number) when an input is missing or the denominator is zero or negative.
Ratios use year-end balances (not averages), so they can be reproduced from one fiscal year.
"""

import math
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import numpy as np
import pandas as pd

from analyst.finance.normalize import ITEMS
from analyst.kpi import TracedMetric
from analyst.store import DataStore

if TYPE_CHECKING:
    from analyst.finance.store import Company

NOT_MEANINGFUL = "not meaningful"
CAGR_YEARS = 5
# column, label, numerator, denominator, scale, kind, what a non-positive denominator means
RATIOS = [
    ("gross_margin_pct", "Gross margin", "gross_profit", "revenue", 100, "percent"),
    ("operating_margin_pct", "Operating margin", "operating_income", "revenue", 100, "percent"),
    ("net_margin_pct", "Net margin", "net_income", "revenue", 100, "percent"),
    ("roe_pct", "Return on equity", "net_income", "shareholders_equity", 100, "percent"),
    ("roa_pct", "Return on assets", "net_income", "total_assets", 100, "percent"),
    ("current_ratio", "Current ratio", "current_assets", "current_liabilities", 1, "number"),
    ("debt_to_equity", "Debt to equity", "total_debt", "shareholders_equity", 1, "number"),
    ("interest_coverage", "Interest coverage", "operating_income", "interest_expense", 1,
     "number"),
    ("fcf_margin_pct", "Free cash flow margin", "free_cash_flow", "revenue", 100, "percent"),
]
DIFFERENCES = [  # column, label, expression, items it needs
    ("free_cash_flow", "Free cash flow", "operating_cash_flow - capital_expenditure",
     ("operating_cash_flow", "capital_expenditure")),
    ("net_debt", "Net debt", "total_debt - cash_and_equivalents",
     ("total_debt", "cash_and_equivalents")),
]
GROWTH = [("revenue_growth_pct", "Revenue growth", "revenue"),
          ("net_income_growth_pct", "Net income growth", "net_income"),
          ("free_cash_flow_growth_pct", "Free cash flow growth", "free_cash_flow")]
NEEDS = {d[0]: d[3] for d in DIFFERENCES}  # derived column -> base items
RATIO_COLUMNS = ([r[0] for r in RATIOS] + [d[0] for d in DIFFERENCES]
                 + [g[0] for g in GROWTH])


@dataclass
class FinMetric(TracedMetric):
    """A TracedMetric for company research, with input provenance and a meaningful flag."""

    company: str = ""
    fiscal_year: int | None = None
    meaningful: bool = True
    reason: str = ""
    inputs: list[dict] = field(default_factory=list)


def base_items(col: str) -> tuple[str, ...]:
    """The reported line items a column is built from (a reported item is its own base)."""
    if col in ITEMS:
        return (col,)
    if col in NEEDS:
        return NEEDS[col]
    parts = next(((r[2], r[3]) for r in RATIOS if r[0] == col),
                 next(((g[2],) for g in GROWTH if g[0] == col), ()))
    return tuple(dict.fromkeys(i for p in parts for i in base_items(p)))


def add_ratios(wide: pd.DataFrame) -> pd.DataFrame:
    """Add free cash flow, net debt, ratios and growth columns to one company's wide table."""
    w = wide.sort_values("fiscal_year").reset_index(drop=True).copy()
    w["free_cash_flow"] = w["operating_cash_flow"] - w["capital_expenditure"]
    w["net_debt"] = w["total_debt"] - w["cash_and_equivalents"]
    for col, _, num, den, scale, _ in RATIOS:
        w[col] = (scale * w[num] / w[den]).where(w[den] > 0).replace([np.inf, -np.inf], np.nan)
    for col, _, base in GROWTH:
        prev = (w["fiscal_year"] - 1).map(w.set_index("fiscal_year")[base])
        w[col] = (100 * (w[base] - prev) / prev).where(prev > 0)
    return w


def _input(long: pd.DataFrame, item: str, fy: int) -> dict:
    r = long[(long["item"] == item) & (long["fiscal_year"] == fy)]
    if r.empty:
        return {"item": item, "label": ITEMS[item][0], "fiscal_year": fy, "value": None,
                "status": "missing"}
    d = r.iloc[0].to_dict()
    return {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in d.items()}


def _inputs(co: "Company", columns: list[str], fy: int) -> list[dict]:
    items = list(dict.fromkeys(i for c in columns for i in base_items(c)))
    return [_input(co.long, i, fy) for i in items]


def _where(co: "Company", fy: int) -> str:
    return f"WHERE ticker = '{co.ticker}' AND fiscal_year = {fy}"


def _label(col: str) -> str:
    return ITEMS[col][0].lower() if col in ITEMS else col.replace("_", " ")


def ratio_metrics(co: "Company", fy: int) -> list[FinMetric]:
    """Every ratio, difference and year-over-year growth for one fiscal year."""
    row = co.wide[co.wide["fiscal_year"] == fy].iloc[0]
    out: list[FinMetric] = []
    for col, label, num, den, scale, kind in RATIOS:
        sql = (f"SELECT CASE WHEN {den} > 0 THEN {scale}.0 * {num} / {den} END\nFROM data "
               f"{_where(co, fy)}")
        formula = f"{scale} * {num} / {den}" if scale != 1 else f"{num} / {den}"
        why = f"{_label(den)} is zero or negative"
        out.append(_build(co, fy, col, label, row[col], kind, formula, sql, [num, den], why,
                          f"{label} = {formula.replace('_', ' ')}, using year-end balances."))
    for col, label, expr, _ in DIFFERENCES:
        sql = f"SELECT {expr}\nFROM data {_where(co, fy)}"
        out.append(_build(co, fy, col, label, row[col], "money", expr, sql, [col], "",
                          f"{label} = {expr.replace('_', ' ')}."))
    for col, label, base in GROWTH:
        out.append(growth_metric(co, fy, col, label, base))
    return out


def _build(co: "Company", fy: int, col: str, label: str, value: float, kind: str, formula: str,
           sql: str, columns: list[str], why_den: str, definition: str) -> FinMetric:
    inputs = _inputs(co, columns, fy)
    missing = [i["label"] for i in inputs if i["value"] is None]
    if missing:
        reason = f"Not reported in the filing: {', '.join(missing)}."
    elif pd.isna(value):
        reason = f"The denominator is not positive ({why_den})." if why_den else "No value."
    else:
        reason = ""
    ok = not reason
    return FinMetric(f"{label}, FY{fy}", float(value) if ok else NOT_MEANINGFUL, definition,
                     formula, columns, sql, kind if ok else "label", co.ticker, fy, ok, reason,
                     inputs)


def growth_metric(co: "Company", fy: int, col: str, label: str, base: str) -> FinMetric:
    """Year-over-year change of `base` in percent versus the previous fiscal year."""
    row = co.wide[co.wide["fiscal_year"] == fy].iloc[0]
    prev = co.wide[co.wide["fiscal_year"] == fy - 1]
    inputs = _inputs(co, [base], fy) + (_inputs(co, [base], fy - 1))
    cur, old = (_cond(base, fy), _cond(base, fy - 1))
    sql = (f"SELECT CASE WHEN {old} > 0 THEN 100.0 * ({cur} - {old}) / {old} END\nFROM data "
           f"WHERE ticker = '{co.ticker}' AND fiscal_year IN ({fy - 1}, {fy})")
    reason = ""
    if prev.empty or any(i["value"] is None for i in inputs):
        reason = f"{_label(base).capitalize()} is not reported for FY{fy} and FY{fy - 1}."
    elif pd.isna(row[col]):
        reason = f"The previous year's {_label(base)} is zero or negative."
    return FinMetric(f"{label}, FY{fy}", NOT_MEANINGFUL if reason else float(row[col]),
                     f"Change in {_label(base)} versus the previous fiscal year.",
                     f"100 * ({base} FY{fy} - {base} FY{fy - 1}) / {base} FY{fy - 1}", [base],
                     sql, "label" if reason else "percent", co.ticker, fy, not reason, reason,
                     inputs)


def _cond(col: str, fy: int) -> str:
    return f"SUM(CASE WHEN fiscal_year = {fy} THEN {col} END)"


def cagr_metric(co: "Company", base: str, label: str, years: int = CAGR_YEARS) -> FinMetric:
    """Compound annual growth of `base` over up to `years` years ending at the latest year."""
    w = co.wide.dropna(subset=[base])
    last = int(co.wide["fiscal_year"].max())
    start = max(last - years, int(w["fiscal_year"].min())) if not w.empty else last
    n = last - start
    inputs = _inputs(co, [base], start) + _inputs(co, [base], last) if n else []
    a = co.wide.set_index("fiscal_year")[base]
    first, end = a.get(start, np.nan), a.get(last, np.nan)
    span = "TRUE" if n >= 1 else "FALSE"
    sql = (f"SELECT CASE WHEN {span} AND {_cond(base, start)} > 0 "
           f"AND {_cond(base, last)} > 0\n  THEN 100.0 * "
           f"(POWER({_cond(base, last)} / {_cond(base, start)}, 1.0 / {max(n, 1)}) - 1) END\n"
           f"FROM data WHERE ticker = '{co.ticker}' AND fiscal_year IN ({start}, {last})")
    reason = ""
    if n < 1 or pd.isna(first) or pd.isna(end):
        reason = f"Not enough years with a reported {_label(base)}."
    elif first <= 0 or end <= 0:
        reason = f"{_label(base).capitalize()} is zero or negative in FY{start} or FY{last}."
    value = NOT_MEANINGFUL if reason else float(100 * ((end / first) ** (1 / n) - 1))
    return FinMetric(f"{label} CAGR, FY{start} to FY{last}", value,
                     f"Compound annual growth of {_label(base)} over {n} years.",
                     f"100 * (({base} FY{last} / {base} FY{start}) ^ (1 / {n}) - 1)", [base], sql,
                     "label" if reason else "percent", co.ticker, last, not reason, reason, inputs)


def cagr_metrics(co: "Company") -> list[FinMetric]:
    """Compound growth for revenue, net income and free cash flow."""
    return [cagr_metric(co, b, label) for label, b in
            (("Revenue", "revenue"), ("Net income", "net_income"),
             ("Free cash flow", "free_cash_flow"))]


def verify_metric(metric: FinMetric, store: DataStore) -> bool:
    """Run the metric's SQL through the guarded store and compare with the pandas value."""
    got = store.run_sql(metric.sql).iloc[0, 0]
    if not metric.meaningful:
        return pd.isna(got)
    return not pd.isna(got) and math.isclose(float(got), float(metric.value), rel_tol=1e-9,
                                             abs_tol=1e-9)

"""Compare up to three companies the user chooses (no automatic peer picking)."""

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go

from analyst.finance.store import Company

MAX_COMPANIES = 3
TABLE_COLUMNS = [  # column, label
    ("revenue", "Revenue"), ("net_income", "Net income"), ("free_cash_flow", "Free cash flow"),
    ("gross_margin_pct", "Gross margin %"), ("operating_margin_pct", "Operating margin %"),
    ("net_margin_pct", "Net margin %"), ("roe_pct", "Return on equity %"),
    ("debt_to_equity", "Debt to equity"), ("current_ratio", "Current ratio"),
    ("fcf_margin_pct", "FCF margin %"), ("revenue_growth_pct", "Revenue growth %")]
COLORS = ["#2563eb", "#d97706", "#059669"]


@dataclass
class Comparison:
    """Aligned comparison: only fiscal years that every company reports."""

    companies: list[Company]
    years: list[int]
    table: pd.DataFrame  # rows: metrics, columns: tickers (latest common year)
    series: pd.DataFrame  # ticker, fiscal_year, period_end + metric columns
    sql: str
    notes: list[str]


def compare(companies: list[Company]) -> Comparison:
    """Compare 2-3 companies on their common fiscal years. Raises ValueError otherwise."""
    if not 2 <= len(companies) <= MAX_COMPANIES:
        raise ValueError(f"Choose 2 to {MAX_COMPANIES} companies to compare.")
    if len({c.ticker for c in companies}) != len(companies):
        raise ValueError("Choose different companies.")
    common = set.intersection(*(set(c.wide["fiscal_year"]) for c in companies))
    if not common:
        raise ValueError("These companies have no fiscal year in common.")
    years = sorted(common)
    cols = [c for c, _ in TABLE_COLUMNS]
    series = pd.concat([c.wide for c in companies])
    series = series[series["fiscal_year"].isin(years)][
        ["ticker", "fiscal_year", "period_end", *cols]].reset_index(drop=True)
    latest = series[series["fiscal_year"] == years[-1]].set_index("ticker")
    table = pd.DataFrame({t: latest.loc[t, cols] for t in latest.index})
    table.index = [label for _, label in TABLE_COLUMNS]
    tickers = ", ".join(f"'{c.ticker}'" for c in companies)
    sql = (f"SELECT ticker, fiscal_year, period_end, {', '.join(cols)}\nFROM data\n"
           f"WHERE ticker IN ({tickers}) AND fiscal_year >= {years[0]}\n"
           "ORDER BY ticker, fiscal_year")
    ends = {c.ticker: c.wide.set_index("fiscal_year").loc[years[-1], "period_end"]
            for c in companies}
    notes = ["Fiscal years are matched by the year in which each fiscal year ends; period end "
             "dates differ: " + ", ".join(f"{t} {d:%Y-%m-%d}" for t, d in ends.items()) + "."]
    for c in companies:
        if missing := c.missing_items(years[-1]):
            notes.append(f"{c.ticker}: not reported for FY{years[-1]}: {', '.join(missing)}.")
    return Comparison(companies, years, table, series, sql, notes)


def indexed_series(comp: Comparison, column: str = "revenue") -> pd.DataFrame:
    """`column` rebased to 100 in the first common year (blank if that year is zero or missing)."""
    s = comp.series.pivot(index="fiscal_year", columns="ticker", values=column)
    base = s.iloc[0]
    out = 100 * s / base
    out.loc[:, ~(base > 0)] = float("nan")
    return out


def indexed_chart(comp: Comparison, column: str = "revenue", label: str = "Revenue") -> go.Figure:
    """Normalized line chart: each company's value relative to the first common year (= 100)."""
    idx = indexed_series(comp, column)
    fig = go.Figure()
    for color, t in zip(COLORS, idx.columns, strict=False):
        fig.add_trace(go.Scatter(x=idx.index, y=idx[t], mode="lines+markers", name=t,
                                 line={"color": color}))
    fig.update_layout(title=f"{label}, indexed (FY{comp.years[0]} = 100)",
                      yaxis_title="index", xaxis={"dtick": 1}, hovermode="x unified",
                      margin={"l": 10, "r": 10, "t": 50, "b": 10},
                      legend={"orientation": "h", "y": -0.15})
    return fig

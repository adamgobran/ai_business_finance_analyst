"""Rule-based strengths, weaknesses, opportunities and risks, computed only from the data.

Every finding states its rule, threshold, supporting numbers and provenance. Qualitative factors
outside the filings (competition, management, products, regulation, the economy) are NOT covered.
"""

from dataclasses import dataclass, field

import pandas as pd

from analyst.finance.fmt import pct
from analyst.finance.ratios import _input, base_items, cagr_metric
from analyst.finance.store import Company

CATEGORIES = ("Strength", "Weakness", "Opportunity", "Risk")
LOOKBACK = 3  # years for trend rules
THRESHOLDS = {
    "margin_trend_pp": 2.0,  # operating margin change over 3 years, percentage points
    "high_net_margin_pct": 15.0,
    "low_leverage_de": 0.5,  # debt to equity
    "high_leverage_de": 2.0,
    "rising_leverage_de": 0.5,  # increase of debt to equity over 3 years
    "strong_current_ratio": 1.5,
    "weak_current_ratio": 1.0,
    "strong_cash_conversion": 1.0,  # operating cash flow / net income
    "weak_cash_conversion": 0.8,
    "growth_cagr_pct": 8.0,
    "capacity_fcf_margin_pct": 10.0,
    "capacity_max_de": 1.0,
    "low_interest_coverage": 3.0,
    "earnings_drop_pct": -20.0,
}
T = THRESHOLDS
FINANCIAL_WORDS = ("bank", "insurance", "credit", "broker", "finance", "savings")
NOT_COVERED = ("Qualitative factors outside the filings (competition, management, products, "
               "regulation, the economy) are not covered. These findings are simple rules on "
               "reported numbers, not a full analysis and not investment advice.")


@dataclass
class SwotFinding:
    """One rule-based finding."""

    id: str
    category: str
    title: str
    rule: str
    threshold: str
    text: str
    sql: str
    inputs: list[dict] = field(default_factory=list)


def swot_findings(co: Company) -> list[SwotFinding]:
    """Apply the documented rules to the latest fiscal year of `co`."""
    w = co.wide.set_index("fiscal_year")
    last = int(w.index.max())
    out: list[SwotFinding] = []

    def v(col: str, fy: int = last) -> float | None:
        if fy not in w.index or pd.isna(w.loc[fy, col]):
            return None
        return float(w.loc[fy, col])

    def add(cat: str, title: str, rule: str, threshold: str, text: str, cols: list[str],
            years: list[int]) -> None:
        items = list(dict.fromkeys(i for c in cols for i in base_items(c)))
        sql = (f"SELECT fiscal_year, {', '.join(cols)}\nFROM data WHERE ticker = '{co.ticker}' "
               f"AND fiscal_year IN ({', '.join(str(y) for y in years)})\nORDER BY fiscal_year")
        out.append(SwotFinding(f"{cat[0]}{sum(f.category == cat for f in out) + 1}", cat, title,
                               rule, threshold, text, sql,
                               [_input(co.long, i, y) for y in years for i in items]))

    base = last - LOOKBACK
    om_now, om_old = v("operating_margin_pct"), v("operating_margin_pct", base)
    if om_now is not None and om_old is not None:
        d = om_now - om_old
        rule = f"Operating margin FY{last} minus FY{base}."
        txt = (f"Operating margin went from {pct(om_old)} in FY{base} to {pct(om_now)} in "
               f"FY{last}.")
        th = f"At least +{T['margin_trend_pp']:.0f} / -{T['margin_trend_pp']:.0f} percentage points"
        if d >= T["margin_trend_pp"]:
            add("Strength", "Operating margin is improving", rule, th, txt,
                ["operating_margin_pct"], [base, last])
        elif d <= -T["margin_trend_pp"]:
            add("Weakness", "Operating margin is shrinking", rule, th, txt,
                ["operating_margin_pct"], [base, last])
    nm = v("net_margin_pct")
    if nm is not None and nm >= T["high_net_margin_pct"]:
        add("Strength", "High net margin", f"Net margin FY{last}.",
            f"At least {T['high_net_margin_pct']:.0f}%", f"Net margin in FY{last} was {pct(nm)}.",
            ["net_margin_pct"], [last])
    elif nm is not None and nm < 0:
        add("Weakness", "The company made a net loss", f"Net margin FY{last}.", "Below 0%",
            f"Net margin in FY{last} was {pct(nm)}.", ["net_margin_pct"], [last])
    de, de_old = v("debt_to_equity"), v("debt_to_equity", base)
    eq, debt = v("shareholders_equity"), v("total_debt")
    if eq is not None and eq <= 0 and debt:
        add("Risk", "Shareholders' equity is zero or negative", f"Equity FY{last}.",
            "Equity of 0 or less with debt outstanding",
            f"Shareholders' equity in FY{last} was not positive, so debt to equity is not "
            "meaningful.", ["shareholders_equity", "total_debt"], [last])
    elif de is not None and de <= T["low_leverage_de"]:
        add("Strength", "Low leverage", f"Debt to equity FY{last}.",
            f"At most {T['low_leverage_de']}", f"Debt to equity in FY{last} was {de:.2f}.",
            ["debt_to_equity"], [last])
    elif de is not None and de >= T["high_leverage_de"]:
        add("Risk", "High leverage", f"Debt to equity FY{last}.",
            f"At least {T['high_leverage_de']}", f"Debt to equity in FY{last} was {de:.2f}.",
            ["debt_to_equity"], [last])
    if de is not None and de_old is not None and de - de_old >= T["rising_leverage_de"]:
        add("Weakness", "Leverage is rising", f"Debt to equity FY{last} minus FY{base}.",
            f"Increase of at least {T['rising_leverage_de']}",
            f"Debt to equity rose from {de_old:.2f} in FY{base} to {de:.2f} in FY{last}.",
            ["debt_to_equity"], [base, last])
    cr = v("current_ratio")
    if cr is not None and cr >= T["strong_current_ratio"]:
        add("Strength", "Comfortable short-term liquidity", f"Current ratio FY{last}.",
            f"At least {T['strong_current_ratio']}", f"Current ratio in FY{last} was {cr:.2f}.",
            ["current_ratio"], [last])
    elif cr is not None and cr < T["weak_current_ratio"]:
        add("Weakness", "Current liabilities exceed current assets", f"Current ratio FY{last}.",
            f"Below {T['weak_current_ratio']}", f"Current ratio in FY{last} was {cr:.2f}.",
            ["current_ratio"], [last])
    ocf, ni = v("operating_cash_flow"), v("net_income")
    financial = any(w_ in co.industry.lower() for w_ in FINANCIAL_WORDS)
    # Banks' operating cash flow mostly reflects lending and trading, so the rule is skipped.
    if ocf is not None and ni is not None and ni > 0 and not financial:
        conv = ocf / ni
        rule = f"Operating cash flow divided by net income, FY{last} (net income above 0)."
        txt = f"Operating cash flow was {conv:.2f} times net income in FY{last}."
        if conv >= T["strong_cash_conversion"]:
            add("Strength", "Profits are backed by cash", rule,
                f"At least {T['strong_cash_conversion']}", txt,
                ["operating_cash_flow", "net_income"], [last])
        elif conv < T["weak_cash_conversion"]:
            add("Weakness", "Weak cash conversion", rule, f"Below {T['weak_cash_conversion']}",
                txt, ["operating_cash_flow", "net_income"], [last])
    growth = [v("revenue_growth_pct", y) for y in range(last - 2, last + 1)]
    if all(g is not None for g in growth):
        gs = ", ".join(pct(g) for g in growth)
        txt = f"Revenue growth in FY{last - 2} to FY{last} was {gs}."
        if all(g > 0 for g in growth):
            add("Strength", "Revenue grew every year", "Revenue growth in the last 3 years.",
                "Positive in all 3 years", txt, ["revenue_growth_pct"],
                list(range(last - 2, last + 1)))
        elif sum(g < 0 for g in growth) >= 2:
            add("Weakness", "Revenue fell in most recent years", "Revenue growth in the last "
                "3 years.", "Negative in at least 2 of 3 years", txt, ["revenue_growth_pct"],
                list(range(last - 2, last + 1)))
    rc = cagr_metric(co, "revenue", "Revenue", LOOKBACK)
    if rc.meaningful and float(rc.value) >= T["growth_cagr_pct"]:
        add("Opportunity", "Sustained revenue growth", f"Revenue CAGR over {LOOKBACK} years.",
            f"At least {T['growth_cagr_pct']:.0f}% a year",
            f"Revenue grew {pct(float(rc.value))} a year (compound) over the last {LOOKBACK} "
            "years.", ["revenue"], [base, last])
    fm = v("fcf_margin_pct")
    if fm is not None and fm >= T["capacity_fcf_margin_pct"] and de is not None and (
            de <= T["capacity_max_de"]):
        add("Opportunity", "Cash generation with moderate debt", "FCF margin and debt to equity "
            f"FY{last}.", f"FCF margin at least {T['capacity_fcf_margin_pct']:.0f}% and debt to "
            f"equity at most {T['capacity_max_de']}",
            f"Free cash flow margin was {pct(fm)} and debt to equity {de:.2f} in FY{last}, "
            "which leaves room to fund investment or return cash (the filings do not say what "
            "management will do).", ["fcf_margin_pct", "debt_to_equity"], [last])
    rg = v("revenue_growth_pct")
    om_prev = v("operating_margin_pct", last - 1)
    if rg is not None and rg > 0 and om_now is not None and om_prev is not None and (
            om_now > om_prev):
        add("Opportunity", "Operating leverage", f"Revenue growth > 0 and operating margin up, "
            f"FY{last - 1} to FY{last}.", "Both true",
            f"Revenue grew {pct(rg)} while operating margin rose from {pct(om_prev)} to "
            f"{pct(om_now)}.", ["revenue_growth_pct", "operating_margin_pct"],
            [last - 1, last])
    ic = v("interest_coverage")
    if ic is not None and ic < T["low_interest_coverage"]:
        add("Risk", "Thin interest coverage", f"Operating income / interest expense FY{last}.",
            f"Below {T['low_interest_coverage']}",
            f"Operating income covered interest expense {ic:.2f} times in FY{last}.",
            ["interest_coverage"], [last])
    fcf = v("free_cash_flow")
    if fcf is not None and fcf < 0:
        add("Risk", "Negative free cash flow", f"Operating cash flow minus capex, FY{last}.",
            "Below 0", f"Free cash flow in FY{last} was negative.", ["free_cash_flow"], [last])
    ng = v("net_income_growth_pct")
    if ng is not None and ng <= T["earnings_drop_pct"]:
        add("Risk", "Net income fell sharply", f"Net income growth FY{last}.",
            f"At or below {T['earnings_drop_pct']:.0f}%",
            f"Net income changed by {pct(ng)} in FY{last}.", ["net_income_growth_pct"],
            [last - 1, last])
    return out

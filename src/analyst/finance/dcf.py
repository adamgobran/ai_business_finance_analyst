"""A simple free cash flow DCF. Illustrative only: not a price target and not advice.

Method: project the starting free cash flow for 5 years at one growth rate, add a terminal value
(Gordon growth), discount everything at one discount rate, subtract net debt, divide by diluted
shares. The discount rate and growth rates are ASSUMPTIONS chosen by the user, not facts.
"""

from dataclasses import dataclass, field

import pandas as pd

from analyst.finance.ratios import FinMetric, _input, cagr_metric
from analyst.finance.store import Company

YEARS = 5
GROWTH_CAP = 0.15  # default growth is never above 15% a year (very few firms sustain more)
GROWTH_FLOOR = 0.0  # default growth is never below 0%: shrinking cash flow needs a user choice
FALLBACK_GROWTH = 0.03  # used only if no historical growth is meaningful
DEFAULT_DISCOUNT = 0.10
DEFAULT_TERMINAL = 0.025
SENSITIVITY_DISCOUNT_STEPS = (-0.02, -0.01, 0.0, 0.01, 0.02)
SENSITIVITY_TERMINAL_STEPS = (-0.01, -0.005, 0.0, 0.005, 0.01)
DISCLAIMER = ("Illustrative result from the assumptions shown, not a price target and not "
              "investment advice. The discount rate is an assumption, not a computed fact.")


class DcfRefusal(ValueError):
    """The DCF cannot be computed with these inputs; the message explains why."""


@dataclass
class DcfInputs:
    """Everything the DCF uses. All can be changed by the user."""

    start_fcf: float | None
    growth: float
    terminal_growth: float
    discount_rate: float
    net_debt: float | None
    shares: float | None


@dataclass
class DcfResult:
    """DCF output with the full working."""

    inputs: DcfInputs
    projection: pd.DataFrame  # year, fcf, discount_factor, present_value
    pv_fcf: float
    terminal_value: float
    pv_terminal: float
    enterprise_value: float
    equity_value: float
    value_per_share: float
    sensitivity: pd.DataFrame  # rows: discount rate, columns: terminal growth
    disclaimer: str = DISCLAIMER


@dataclass
class Defaults:
    """Starting values for the DCF taken from the company's data, with where they came from."""

    inputs: DcfInputs
    growth_note: str
    fcf_note: str
    provenance: list[dict] = field(default_factory=list)
    metrics: list[FinMetric] = field(default_factory=list)


def starting_fcf(co: Company, method: str = "last") -> tuple[float | None, str, list[dict]]:
    """(value, description, input provenance). method: 'last' year or '3y' average."""
    w = co.wide.set_index("fiscal_year")["free_cash_flow"].dropna()
    if w.empty:
        return None, "Free cash flow is not available.", []
    last = int(w.index.max())
    years = [last] if method == "last" else [y for y in (last - 2, last - 1, last) if y in w.index]
    if method != "last" and len(years) < 3:
        return None, "Fewer than 3 consecutive years of free cash flow are available.", []
    prov = [_input(co.long, i, y) for y in years
            for i in ("operating_cash_flow", "capital_expenditure")]
    label = f"FY{last}" if method == "last" else f"average of FY{years[0]}-FY{last}"
    return float(w.loc[years].mean()), f"Free cash flow, {label}.", prov


def defaults_for(co: Company, method: str = "last") -> Defaults:
    """Default DCF inputs: starting FCF, capped historical growth, data-based net debt/shares."""
    fcf, fcf_note, prov = starting_fcf(co, method)
    metrics = [cagr_metric(co, "free_cash_flow", "Free cash flow"),
               cagr_metric(co, "revenue", "Revenue")]
    hist = next((float(m.value) / 100 for m in metrics if m.meaningful), None)
    if hist is None:
        growth, note = FALLBACK_GROWTH, (f"No meaningful historical growth; using "
                                         f"{FALLBACK_GROWTH:.0%}.")
    else:
        growth = min(max(hist, GROWTH_FLOOR), GROWTH_CAP)
        src = next(m.name for m in metrics if m.meaningful)
        note = (f"{src} is {hist:.1%}; the default is kept between {GROWTH_FLOOR:.0%} and "
                f"{GROWTH_CAP:.0%}: {growth:.1%}.")
    last = co.wide.sort_values("fiscal_year").iloc[-1]
    net_debt = None if pd.isna(last["net_debt"]) else float(last["net_debt"])
    shares = None if pd.isna(last["diluted_shares"]) else float(last["diluted_shares"])
    return Defaults(DcfInputs(fcf, growth, DEFAULT_TERMINAL,
                              DEFAULT_DISCOUNT, net_debt, shares), note, fcf_note, prov, metrics)


def check(i: DcfInputs) -> None:
    """Raise DcfRefusal with a clear reason if the DCF should not be computed."""
    if i.start_fcf is None or i.start_fcf != i.start_fcf:
        raise DcfRefusal("Free cash flow cannot be computed because operating cash flow or "
                         "capital expenditure is not reported for this company (common for "
                         "banks). Nothing was computed.")
    if i.start_fcf <= 0:
        raise DcfRefusal("The starting free cash flow is zero or negative, so a free cash flow "
                         "DCF is not meaningful for this company. Nothing was computed.")
    if i.discount_rate <= 0:
        raise DcfRefusal("The discount rate must be above 0%.")
    if i.terminal_growth >= i.discount_rate:
        raise DcfRefusal(f"The terminal growth rate ({i.terminal_growth:.1%}) must be below the "
                         f"discount rate ({i.discount_rate:.1%}); otherwise the terminal value "
                         "is infinite or negative. Nothing was computed.")
    if i.net_debt is None:
        raise DcfRefusal("Net debt is not reported in the filings for this company (total debt "
                         "or cash is missing). Enter your own net debt to continue.")
    if i.shares is None or i.shares <= 0:
        raise DcfRefusal("Diluted shares outstanding are not reported. Enter the number of "
                         "shares to continue.")


def _value(i: DcfInputs, discount: float, terminal: float) -> tuple[pd.DataFrame, float, float]:
    assert i.start_fcf is not None
    rows = []
    for t in range(1, YEARS + 1):
        fcf = i.start_fcf * (1 + i.growth) ** t
        df = 1 / (1 + discount) ** t
        rows.append({"year": t, "fcf": fcf, "discount_factor": df, "present_value": fcf * df})
    proj = pd.DataFrame(rows)
    tv = proj["fcf"].iloc[-1] * (1 + terminal) / (discount - terminal)
    return proj, tv, tv * proj["discount_factor"].iloc[-1]


def run_dcf(i: DcfInputs) -> DcfResult:
    """Compute the DCF. Raises DcfRefusal when the inputs make it meaningless."""
    check(i)
    assert i.net_debt is not None and i.shares is not None
    assert i.start_fcf is not None
    proj, tv, pv_tv = _value(i, i.discount_rate, i.terminal_growth)
    pv_fcf = float(proj["present_value"].sum())
    ev = pv_fcf + pv_tv
    equity = ev - i.net_debt
    return DcfResult(i, proj, pv_fcf, tv, pv_tv, ev, equity, equity / i.shares,
                     sensitivity(i))


def sensitivity(i: DcfInputs) -> pd.DataFrame:
    """Value per share for discount rate (rows) against terminal growth (columns). Cells where
    terminal growth is not below the discount rate are blank (not meaningful)."""
    assert i.net_debt is not None and i.shares is not None and i.start_fcf is not None
    rates = [round(i.discount_rate + s, 6) for s in SENSITIVITY_DISCOUNT_STEPS]
    growths = [round(i.terminal_growth + s, 6) for s in SENSITIVITY_TERMINAL_STEPS]
    out = pd.DataFrame(index=rates, columns=growths, dtype=float)
    for r in rates:
        for g in growths:
            if r > 0 and g < r:
                proj, _, pv_tv = _value(i, r, g)
                out.loc[r, g] = (proj["present_value"].sum() + pv_tv - i.net_debt) / i.shares
    out.index.name, out.columns.name = "discount rate", "terminal growth"
    return out


def dcf_sql(co: Company) -> str:
    """SQL returning the data-based inputs of the DCF for the latest year."""
    return ("SELECT free_cash_flow, net_debt, diluted_shares\nFROM data "
            f"WHERE ticker = '{co.ticker}' AND fiscal_year = {co.latest_year}")

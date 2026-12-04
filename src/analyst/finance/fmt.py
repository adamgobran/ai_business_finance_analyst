"""Number formatting for company research (display only; nothing is calculated here)."""

import math

from analyst.finance.ratios import NOT_MEANINGFUL, FinMetric


def money(x: float | None) -> str:
    """$391.0 billion, $52.3 million, $1,200 ... or 'not reported'."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "not reported"
    sign, a = ("-" if x < 0 else ""), abs(x)
    for scale, word in ((1e12, "trillion"), (1e9, "billion"), (1e6, "million")):
        if a >= scale:
            return f"{sign}${a / scale:,.1f} {word}"
    return f"{sign}${a:,.0f}"


def pct(x: float | None, digits: int = 1) -> str:
    """12.3% or 'not meaningful'."""
    return NOT_MEANINGFUL if x is None or math.isnan(x) else f"{x:,.{digits}f}%"


def metric_text(m: FinMetric) -> str:
    """A metric's value as text, by its kind."""
    if not m.meaningful:
        return NOT_MEANINGFUL
    v = float(m.value)
    return {"percent": pct(v), "money": money(v)}.get(m.kind, f"{v:,.2f}")

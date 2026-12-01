"""Golden questions: expected answers computed with trusted pandas code, plus a reference SQL.

`matches(result, expected)` decides if a query result answers the question:
- number: some numeric cell equals it (tolerance 0.05 + 1e-6 relative); a cell x 100 or / 100
  also counts, so a fraction matches a percentage.
- str: the first row has a text cell equal to it (case ignored).
- Timestamp (a month): the first row has a date in that month, a 'YYYY-MM' text, or the year
  and month as numbers.
- dict {label: number}: every label has a row with that text and a matching number.
- list: the text column lists these labels first, in this order.
- UNANSWERABLE: the model must refuse instead of writing a query.
"""

import math
import numbers
from collections.abc import Callable
from dataclasses import dataclass

import pandas as pd

UNANSWERABLE = "UNANSWERABLE"


@dataclass
class Golden:
    """One question, how to compute its answer in pandas, and an SQL that should agree."""

    question: str
    expected: Callable[[pd.DataFrame], object]
    sql: str | None  # None for unanswerable questions


def _num_ok(cell: object, exp: float) -> bool:
    if isinstance(cell, bool) or not isinstance(cell, numbers.Real) or pd.isna(cell):
        return False
    return any(math.isclose(float(cell) * k, exp, rel_tol=1e-6, abs_tol=0.05)
               for k in (1, 100, 0.01))


def _texts(row: pd.Series) -> list[str]:
    return [str(v).strip().lower() for v in row if isinstance(v, str)]


def _month_ok(row: pd.Series, t: pd.Timestamp) -> bool:
    for v in row:
        if isinstance(v, pd.Timestamp | pd.Period) and (v.year, v.month) == (t.year, t.month):
            return True
        if isinstance(v, str) and f"{t:%Y-%m}" in v:
            return True
    nums = [float(v) for v in row if isinstance(v, numbers.Real) and not isinstance(v, bool)]
    return t.year in nums and t.month in nums


def matches(result: pd.DataFrame | None, expected: object) -> bool:
    """True if `result` answers the question whose correct answer is `expected`."""
    if result is None or result.empty:
        return False
    rows = [row for _, row in result.iterrows()]
    if isinstance(expected, pd.Timestamp):
        return _month_ok(rows[0], expected)
    if isinstance(expected, str):
        return expected.lower() in _texts(rows[0])
    if isinstance(expected, numbers.Real):
        return any(_num_ok(v, float(expected)) for row in rows for v in row)
    if isinstance(expected, dict):
        return all(any(str(label).lower() in _texts(row) and any(_num_ok(v, float(val))
                                                                 for v in row) for row in rows)
                   for label, val in expected.items())
    if isinstance(expected, list):
        labels = [t[0] for t in (_texts(row) for row in rows) if t]
        return labels[:len(expected)] == [str(e).lower() for e in expected]
    raise TypeError(f"Unsupported expected value: {expected!r}")


def load(name: str) -> list[Golden]:
    """Golden questions for a sample file name such as 'retail_sales.csv'."""
    from . import retail_sales, saas_subscriptions

    return {"retail_sales.csv": retail_sales.QUESTIONS,
            "saas_subscriptions.csv": saas_subscriptions.QUESTIONS}[name]

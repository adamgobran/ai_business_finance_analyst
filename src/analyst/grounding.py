"""Grounding check: every number in AI-written text must come from verified data.

A number in the text is accepted if, after correct rounding to the decimals it is written with,
it equals one of:
- a number in the source values (or its absolute value),
- a number that appears in the context text (the question, the SQL, the findings),
- for percentages only: a value x 100, a ratio 100*a/b, a change 100*(a-b)/b between two values
  of the same column, or a value's share of its column total.
ISO dates (2024-08-14) must appear in the source as dates. "1.2 million", "3.4k", "$5" and
"12%" are understood. Anything else fails the check.
"""

import math
import re
from collections.abc import Iterable

import pandas as pd

DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER = re.compile(r"""
    (?<![\w.])(?P<sign>-)?\$?(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)
    \s?(?P<unit>%|percent\b|per\ cent\b|thousand\b|million\b|billion\b|[kKmMbB]\b)?
""", re.VERBOSE)
SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "b": 1e9}
PERCENT = {"%", "percent", "per cent"}
MAX_PAIR_VALUES = 60  # per column, to keep the pairwise percentage check small


def parse_numbers(text: str) -> list[tuple[str, float, float, bool]]:
    """(as written, value, rounding tolerance, is percent) for each number in `text`."""
    out = []
    for m in NUMBER.finditer(DATE.sub(" ", text)):
        num = m.group("num").replace(",", "")
        unit = (m.group("unit") or "").lower()
        scale = SCALE.get(unit, 1.0)
        decimals = len(num.split(".")[1]) if "." in num else 0
        value = float(num) * scale * (-1 if m.group("sign") else 1)
        out.append((m.group().strip(), value, 0.5 * 10 ** -decimals * scale, unit in PERCENT))
    return out


def table_columns(df: pd.DataFrame) -> list[list[float]]:
    """Numeric values per column (dates are handled by `table_dates`)."""
    cols: list[list[float]] = []
    for c in df.columns:
        s = df[c].dropna()
        if pd.api.types.is_bool_dtype(s):
            continue
        if pd.api.types.is_numeric_dtype(s):
            cols.append([float(v) for v in s])
    return cols


def table_dates(df: pd.DataFrame) -> set[str]:
    """Every date in the table as YYYY-MM-DD."""
    out: set[str] = set()
    for c in df.columns:
        s = df[c].dropna()
        if pd.api.types.is_datetime64_any_dtype(s):
            out |= {f"{t:%Y-%m-%d}" for t in s}
        else:
            out |= {d for v in s.astype(str) for d in DATE.findall(v)}
    return out


def unsupported_numbers(text: str, columns: list[list[float]], context: str = "",
                        dates: Iterable[str] = ()) -> list[str]:
    """Numbers (and dates) in `text` that the source does not support. Empty list = grounded.

    The year, month and day of each allowed date count as exact numbers (not for percentages).
    """
    allowed_dates = set(dates) | set(DATE.findall(context))
    date_parts = {float(p) for d in allowed_dates for p in d.split("-")}
    plain = sorted({abs(v) for col in columns for v in col} | date_parts
                   | {abs(v) for _, v, _, _ in parse_numbers(context)})
    bad = [d for d in DATE.findall(text) if d not in allowed_dates]
    pct: list[float] | None = None
    for written, value, tol, is_pct in parse_numbers(text):
        if _near(abs(value), plain, tol):
            continue
        if is_pct:
            pct = pct if pct is not None else _percentages(columns)
            if _near(abs(value), pct, tol):
                continue
        bad.append(written)
    return bad


def _near(value: float, sorted_values: list[float], tol: float) -> bool:
    """True if some candidate is within `tol` (plus float noise) of `value`."""
    tol = tol * (1 + 1e-9) + 1e-9
    return any(math.isclose(c, value, abs_tol=tol) for c in sorted_values
               if value - tol <= c <= value + tol)


def _percentages(columns: list[list[float]]) -> list[float]:
    out: set[float] = set()
    for col in columns:
        vals = col[:MAX_PAIR_VALUES]
        total = sum(vals)
        for a in vals:
            out.add(abs(100 * a))
            if total:
                out.add(abs(100 * a / total))
            for b in vals:
                if b:
                    out.add(abs(100 * a / b))
                    out.add(abs(100 * (a - b) / b))
    return sorted(out)

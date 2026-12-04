"""Small hand-made company facts in the real SEC companyfacts shape (no network)."""

import pandas as pd

from analyst.finance.normalize import normalize_facts
from analyst.finance.store import Company, make_company


def entry(end: str, val: float, start: str | None = None, form: str = "10-K",
          filed: str = "2025-02-01", accn: str = "0000000001-25-000001") -> dict:
    e = {"end": end, "val": val, "accn": accn, "fy": 2025, "fp": "FY", "form": form,
         "filed": filed}
    if start:
        e["start"] = start
    return e


def fy(year: int, val: float, **kw: object) -> dict:
    """A full-calendar-year flow entry."""
    return entry(f"{year}-12-31", val, f"{year}-01-01", **kw)  # type: ignore[arg-type]


def facts(**tags: tuple[str, list[dict]]) -> dict:
    """{'Revenues': ('USD', [entries])} -> companyfacts JSON."""
    return {"cik": 1, "entityName": "Test Co", "facts": {"us-gaap": {
        t: {"units": {unit: ents}} for t, (unit, ents) in tags.items()}}}


def simple_company(rows: dict[int, dict[str, float]], ticker: str = "TST") -> Company:
    """A Company from {year: {item: value}} using plain reported tags."""
    from analyst.finance.normalize import ITEMS

    tags = {}
    for year, items in rows.items():
        for item, v in items.items():
            _, kind, unit, item_tags = ITEMS[item]
            tag = item_tags[0] if item_tags else "LongTermDebtNoncurrent"
            ent = fy(year, v) if kind == "flow" else entry(f"{year}-12-31", v)
            tags.setdefault(tag, (unit, []))[1].append(ent)
    long = normalize_facts(facts(**tags), 1)
    return make_company(ticker, "Test Co", 1, "Testing", "1231", long, "snapshot",
                        pd.Timestamp("2025-01-01").date())

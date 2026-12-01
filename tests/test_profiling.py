"""Profiling: column roles on both sample datasets."""

import pandas as pd

from analyst.profiling import profile


def roles(df: pd.DataFrame) -> dict[str, str]:
    return {p.name: p.role for p in profile(df)}


def test_retail_roles(retail: tuple) -> None:
    r = roles(retail[0])
    assert r["order_id"] == r["customer_id"] == "identifier"
    assert r["order_date"] == "date"
    assert r["region"] == r["category"] == r["product"] == "dimension"
    assert r["revenue"] == r["cost"] == r["quantity"] == "measure"


def test_saas_roles(saas: tuple) -> None:
    assert roles(saas[0]) == {"customer_id": "identifier", "signup_date": "date",
                              "plan": "dimension", "country": "dimension", "mrr": "measure",
                              "churned": "flag"}


def test_free_text_and_yes_no_flag() -> None:
    df = pd.DataFrame({"note": [f"This is a long free text comment number {i}"
                                for i in range(60)],
                       "active": ["yes", "no"] * 30})
    assert roles(df) == {"note": "free text", "active": "flag"}


def test_stats_and_reason(retail: tuple) -> None:
    p = {x.name: x for x in profile(retail[0])}
    assert p["customer_id"].missing == 397 and p["customer_id"].reason
    assert p["revenue"].total == retail[0]["revenue"].sum()

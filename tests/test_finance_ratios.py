"""Ratios: hand-computed values, not-meaningful cases, and SQL that reproduces every metric."""

import math

import pytest

from analyst.finance.ratios import (
    NOT_MEANINGFUL,
    cagr_metrics,
    ratio_metrics,
    verify_metric,
)
from analyst.finance.store import finance_store
from finance_fixtures import simple_company

Y22 = {"revenue": 100.0, "gross_profit": 40.0, "operating_income": 20.0, "net_income": 10.0,
       "shareholders_equity": 50.0, "total_assets": 200.0, "total_debt": 25.0,
       "cash_and_equivalents": 5.0, "current_assets": 60.0, "current_liabilities": 40.0,
       "operating_cash_flow": 30.0, "capital_expenditure": 10.0, "interest_expense": 4.0}
Y23 = {**Y22, "revenue": 120.0, "net_income": 15.0, "shareholders_equity": -5.0,
       "interest_expense": 0.0}
CO = simple_company({2022: Y22, 2023: Y23})


def by_name(fy: int) -> dict:
    return {m.name.split(",")[0]: m for m in ratio_metrics(CO, fy)}


def test_hand_computed_ratios() -> None:
    m = by_name(2022)
    expect = {"Gross margin": 40, "Operating margin": 20, "Net margin": 10,
              "Return on equity": 20, "Return on assets": 5, "Current ratio": 1.5,
              "Debt to equity": 0.5, "Interest coverage": 5, "Free cash flow": 20,
              "Free cash flow margin": 20, "Net debt": 20}
    for name, value in expect.items():
        assert math.isclose(m[name].value, value), name
    assert m["Revenue growth"].reason  # no FY2021 data: explicit, not a guess


def test_growth_and_not_meaningful_cases() -> None:
    m = by_name(2023)
    assert math.isclose(m["Revenue growth"].value, 20.0)
    assert math.isclose(m["Net income growth"].value, 50.0)
    assert m["Return on equity"].value == NOT_MEANINGFUL  # negative equity
    assert "zero or negative" in m["Return on equity"].reason
    assert m["Debt to equity"].value == NOT_MEANINGFUL
    assert m["Interest coverage"].value == NOT_MEANINGFUL  # zero interest expense


def test_missing_input_is_not_meaningful_and_named() -> None:
    co = simple_company({2022: {"revenue": 100.0}})
    m = by_name_for(co, 2022)
    assert m["Gross margin"].value == NOT_MEANINGFUL
    assert "Gross profit" in m["Gross margin"].reason and not m["Gross margin"].meaningful


def by_name_for(co, fy):
    return {m.name.split(",")[0]: m for m in ratio_metrics(co, fy)}


def test_inputs_carry_provenance() -> None:
    m = by_name(2022)["Gross margin"]
    assert {i["item"] for i in m.inputs} == {"gross_profit", "revenue"}
    assert all(i["tag"] and i["filed"] and i["source_url"] for i in m.inputs)
    fcf = by_name(2022)["Free cash flow margin"]
    assert {"operating_cash_flow", "capital_expenditure", "revenue"} <= {
        i["item"] for i in fcf.inputs}


def test_cagr() -> None:
    cagr = {m.name.split(" CAGR")[0]: m for m in cagr_metrics(CO)}
    assert math.isclose(cagr["Revenue"].value, 20.0)  # 100 -> 120 in 1 year
    assert cagr["Revenue"].name.endswith("FY2022 to FY2023")
    assert cagr["Free cash flow"].meaningful


@pytest.mark.parametrize("co", [CO, simple_company({2022: {"revenue": 100.0}})])
def test_every_metric_sql_matches_pandas(co) -> None:
    store = finance_store([co])
    metrics = [m for fy in co.wide["fiscal_year"] for m in ratio_metrics(co, int(fy))]
    metrics += cagr_metrics(co)
    assert metrics
    for m in metrics:
        assert verify_metric(m, store), (m.name, m.value, m.sql)

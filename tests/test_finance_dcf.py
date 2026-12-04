"""DCF: hand-computed example and every refusal case."""

import math

import pytest

from analyst.finance.dcf import (
    GROWTH_CAP,
    DcfInputs,
    DcfRefusal,
    defaults_for,
    run_dcf,
    starting_fcf,
)
from analyst.finance.store import load_snapshot
from finance_fixtures import simple_company

BASE = DcfInputs(100.0, 0.0, 0.02, 0.10, 200.0, 10.0)


def test_hand_computed_example() -> None:
    # FCF 100 flat for 5 years at 10%: PV = 100 * (1 - 1.1^-5) / 0.1 = 379.0787
    # Terminal value = 100 * 1.02 / (0.10 - 0.02) = 1275, discounted 5 years = 791.6741
    r = run_dcf(BASE)
    assert math.isclose(r.pv_fcf, 379.0787, abs_tol=1e-3)
    assert math.isclose(r.terminal_value, 1275.0)
    assert math.isclose(r.pv_terminal, 791.6741, abs_tol=1e-3)
    assert math.isclose(r.enterprise_value, 1170.7528, abs_tol=1e-3)
    assert math.isclose(r.equity_value, 970.7528, abs_tol=1e-3)
    assert math.isclose(r.value_per_share, 97.07528, abs_tol=1e-4)
    assert "not a price target" in r.disclaimer and "assumption" in r.disclaimer


def test_growth_applies_to_each_year() -> None:
    r = run_dcf(DcfInputs(100.0, 0.10, 0.02, 0.10, 0.0, 1.0))
    assert math.isclose(r.projection["fcf"].iloc[0], 110.0)
    assert math.isclose(r.projection["fcf"].iloc[4], 100 * 1.1**5)
    # growth equals the discount rate: each year's present value is exactly 100
    assert math.isclose(r.pv_fcf, 500.0)


def test_sensitivity_table() -> None:
    r = run_dcf(BASE)
    s = r.sensitivity
    assert s.shape == (5, 5) and math.isclose(s.loc[0.10, 0.02], r.value_per_share)
    assert s.loc[0.08, 0.02] > r.value_per_share > s.loc[0.12, 0.02]  # lower rate, higher value
    low = run_dcf(DcfInputs(100.0, 0.0, 0.025, 0.03, 0.0, 1.0)).sensitivity
    assert low.loc[0.01, 0.015] != low.loc[0.01, 0.015]  # growth >= rate: blank, not a number


@pytest.mark.parametrize("change, words", [
    ({"start_fcf": -5.0}, "zero or negative"),
    ({"start_fcf": 0.0}, "zero or negative"),
    ({"start_fcf": None}, "not reported"),
    ({"terminal_growth": 0.10}, "must be below the discount rate"),
    ({"terminal_growth": 0.12}, "must be below the discount rate"),
    ({"discount_rate": 0.0}, "above 0%"),
    ({"net_debt": None}, "Net debt is not reported"),
    ({"shares": None}, "shares"),
    ({"shares": 0.0}, "shares"),
])
def test_refusals(change: dict, words: str) -> None:
    inputs = DcfInputs(**{**BASE.__dict__, **change})
    with pytest.raises(DcfRefusal, match=words):
        run_dcf(inputs)


def test_defaults_capped_and_from_data() -> None:
    cvx = load_snapshot("CVX")  # free cash flow CAGR is far above the cap
    d = defaults_for(cvx)
    assert d.inputs.growth == GROWTH_CAP and "kept between" in d.growth_note
    last = cvx.wide.sort_values("fiscal_year").iloc[-1]
    assert d.inputs.start_fcf == last["free_cash_flow"] and d.inputs.net_debt == last["net_debt"]
    assert d.inputs.shares == last["diluted_shares"]


def test_three_year_average_start() -> None:
    co = simple_company({y: {"operating_cash_flow": 30.0 + y - 2021, "capital_expenditure": 10.0}
                         for y in (2021, 2022, 2023)})
    v, note, prov = starting_fcf(co, "3y")
    assert math.isclose(v, 21.0) and "average" in note and len(prov) == 6
    assert starting_fcf(co, "last")[0] == 22.0
    assert starting_fcf(simple_company({2023: {"operating_cash_flow": 1.0}}), "3y")[0] is None


def test_bank_snapshot_refuses_with_clear_reason() -> None:
    d = defaults_for(load_snapshot("JPM"))
    with pytest.raises(DcfRefusal, match="not reported"):
        run_dcf(d.inputs)

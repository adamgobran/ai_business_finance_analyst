"""Normalization of raw XBRL facts: tag fallbacks, restatements, fiscal years, missing items."""

import pytest

from analyst.finance.normalize import fiscal_year_of, normalize_facts, to_wide
from finance_fixtures import entry, facts, fy


def val(long, item, year):
    r = long[(long["item"] == item) & (long["fiscal_year"] == year)].iloc[0]
    return r


def test_tag_fallback_uses_preferred_tag_then_next_per_year() -> None:
    raw = facts(
        Revenues=("USD", [fy(2020, 100), fy(2021, 110)]),
        RevenueFromContractWithCustomerExcludingAssessedTax=("USD", [fy(2021, 111)]))
    long = normalize_facts(raw, 1)
    r20 = val(long, "revenue", 2020)  # only Revenues has 2020: fallback to it
    assert r20.value == 100 and r20.tag == "Revenues"
    r21 = val(long, "revenue", 2021)  # headline total (Revenues) wins over contract revenue
    assert r21.value == 110 and r21.tag == "Revenues"
    long = normalize_facts(facts(
        RevenueFromContractWithCustomerExcludingAssessedTax=("USD", [fy(2021, 111)])), 1)
    assert val(long, "revenue", 2021).value == 111  # no Revenues: narrower tag is used


def test_restatement_prefers_most_recently_filed() -> None:
    raw = facts(Revenues=("USD", [
        fy(2020, 100, filed="2021-02-01", accn="A-21-1"),
        fy(2020, 95, filed="2022-02-01", accn="A-22-1"),  # restated in the next 10-K
        fy(2021, 120, filed="2022-02-01", accn="A-22-1")]))
    r = val(normalize_facts(raw, 1), "revenue", 2020)
    assert r.value == 95 and r.accession == "A-22-1" and r.filed == "2022-02-01"
    assert r.source_url == "https://www.sec.gov/Archives/edgar/data/1/A221/A-22-1-index.htm"


def test_only_annual_full_year_10k_data() -> None:
    raw = facts(Revenues=("USD", [
        entry("2020-12-31", 25, "2020-10-01"),  # a quarter inside a 10-K
        entry("2020-12-31", 99, "2020-01-01", form="10-Q"),  # not an annual report
        fy(2020, 100)]))
    long = normalize_facts(raw, 1)
    assert list(long[long["item"] == "revenue"]["value"]) == [100]


def test_non_december_fiscal_years() -> None:
    assert fiscal_year_of(__import__("datetime").date(2021, 1, 2)) == 2020  # 52/53-week year
    raw = facts(
        Revenues=("USD", [entry("2024-09-28", 391, "2023-10-01"),
                          entry("2025-01-31", 700, "2024-02-01")]),
        Assets=("USD", [entry("2024-09-28", 365), entry("2024-06-29", 1)]))
    long = normalize_facts(raw, 1)
    assert val(long, "revenue", 2024).period_end == "2024-09-28"
    assert val(long, "revenue", 2025).period_end == "2025-01-31"
    assert val(long, "total_assets", 2024).value == 365  # balance sheet on the year end only


def test_missing_items_stay_missing_never_estimated() -> None:
    long = normalize_facts(facts(Revenues=("USD", [fy(2020, 100), fy(2021, 110)])), 1)
    r = val(long, "net_income", 2021)
    assert r.status == "missing" and r.value != r.value  # NaN
    assert val(long, "gross_profit", 2021).status == "missing"
    assert to_wide(long)["net_income"].isna().all()


def test_gross_profit_derived_only_from_reported_revenue_and_cost() -> None:
    raw = facts(Revenues=("USD", [fy(2020, 100)]), CostOfRevenue=("USD", [fy(2020, 40)]))
    r = val(normalize_facts(raw, 1), "gross_profit", 2020)
    assert r.value == 60 and r.status == "derived" and "derived" in r.tag


def test_total_debt_parts_and_missing() -> None:
    raw = facts(Revenues=("USD", [fy(2020, 1), fy(2021, 1)]),
                LongTermDebtNoncurrent=("USD", [entry("2020-12-31", 70)]),
                LongTermDebtCurrent=("USD", [entry("2020-12-31", 20)]),
                CommercialPaper=("USD", [entry("2020-12-31", 5)]))
    long = normalize_facts(raw, 1)
    d = val(long, "total_debt", 2020)
    assert d.value == 95 and d.status == "derived" and "CommercialPaper" in d.tag
    assert val(long, "total_debt", 2021).status == "missing"


def test_provenance_fields_present() -> None:
    long = normalize_facts(facts(Revenues=("USD", [fy(2020, 100)])), 1)
    r = val(long, "revenue", 2020)
    assert (r.tag, r.form, r.filed, r.period_end, r.fiscal_year) == (
        "Revenues", "10-K", "2025-02-01", "2020-12-31", 2020)
    assert r.source_url.endswith("0000000001-25-000001-index.htm")


def test_wide_table_one_row_per_year() -> None:
    long = normalize_facts(facts(Revenues=("USD", [fy(2020, 100), fy(2021, 110)])), 1)
    w = to_wide(long)
    assert list(w["fiscal_year"]) == [2020, 2021] and list(w["revenue"]) == [100, 110]
    assert {"revenue", "total_debt", "latest_filing_date"} <= set(w.columns)


@pytest.mark.parametrize("year", range(2011, 2013))
def test_ten_years_limit(year: int) -> None:
    raw = facts(Revenues=("USD", [fy(y, 1) for y in range(2000, 2022)]))
    assert normalize_facts(raw, 1)["fiscal_year"].nunique() == 10

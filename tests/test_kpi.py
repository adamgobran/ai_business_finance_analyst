"""KPIs: detection, and agreement between pandas and the guarded SQL for every KPI."""

import pytest

from analyst.kpi import detect_kpis, verify
from analyst.profiling import profile
from analyst.sql_guard import validate
from analyst.store import DataStore


@pytest.mark.parametrize("name", ["retail", "saas"])
def test_every_kpi_sql_matches_pandas(name: str, request: pytest.FixtureRequest) -> None:
    df = request.getfixturevalue(name)[0]
    kpis = detect_kpis(df, profile(df))
    store = DataStore(df)
    assert kpis
    for k in kpis:
        validate(k.sql, list(df.columns))  # raises if the guard rejects it
        assert verify(k, store), k.name


def test_retail_kpis(retail: tuple) -> None:
    df = retail[0]
    k = {m.name: m for m in detect_kpis(df, profile(df))}
    assert k["Total revenue"].value == pytest.approx(df["revenue"].sum())
    assert "Gross margin" in k and "Distinct order_id" in k
    assert "revenue growth, Dec 2025 vs Nov 2025" in k
    assert k["Bottom region by revenue"].value != "Unknown"
    assert all(m.definition and m.formula and m.columns and m.sql for m in k.values())


def test_saas_kpis(saas: tuple) -> None:
    df = saas[0]
    names = {m.name for m in detect_kpis(df, profile(df))}
    assert {"Total mrr", "Top plan by mrr", "Share of rows where churned is true"} <= names
    assert "Gross margin" not in names

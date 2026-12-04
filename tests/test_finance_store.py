"""Snapshots, the long and wide DuckDB tables, and the existing NLQ pipeline on the wide table."""

import json

from analyst.finance.store import (
    finance_store,
    load_snapshot,
    long_connection,
    save_snapshot,
    snapshot_list,
)
from analyst.llm import FakeProvider
from analyst.nlq import answer_question, schema_description
from analyst.profiling import profile
from finance_fixtures import simple_company

ROWS = {2022: {"revenue": 100.0, "net_income": 10.0}, 2023: {"revenue": 120.0, "net_income": 18.0}}


def test_snapshots_exist_for_five_companies_with_dates() -> None:
    tickers = {r["ticker"] for r in snapshot_list()}
    assert tickers == {"AAPL", "WMT", "CVX", "JNJ", "JPM"}
    for t in tickers:
        co = load_snapshot(t)
        assert co and co.source == "snapshot" and co.fetched.year >= 2026
        assert co.long["source_url"].str.startswith("https://www.sec.gov/Archives/").any()


def test_snapshot_roundtrip(tmp_path) -> None:
    co = simple_company(ROWS)
    save_snapshot(co, tmp_path)
    back = load_snapshot("TST", tmp_path)
    assert back and back.wide["revenue"].tolist() == [100.0, 120.0]
    assert json.loads((tmp_path / "TST.json").read_text())["fetched"] == co.fetched.isoformat()
    assert load_snapshot("NOPE", tmp_path) is None


def test_long_table_in_duckdb_has_provenance() -> None:
    con = long_connection([simple_company(ROWS)])
    r = con.execute("SELECT tag, filed, accession FROM facts_long WHERE item = 'revenue' "
                    "AND fiscal_year = 2023").fetchone()
    assert r[0] == "Revenues" and r[1] and r[2]


def test_wide_table_is_table_data_and_nlq_works_unchanged() -> None:
    co = simple_company(ROWS)
    store = finance_store([co])
    assert store.run_sql("SELECT revenue FROM data WHERE fiscal_year = 2023").iloc[0, 0] == 120
    schema = schema_description(co.wide, profile(co.wide))
    sql = "SELECT fiscal_year, revenue FROM data ORDER BY fiscal_year DESC"
    provider = FakeProvider([json.dumps({"sql": sql}), "Revenue in 2023 was 120."])
    ans = answer_question("What was revenue in the latest year?", store, schema, provider)
    assert not ans.error and ans.grounded is True and ans.result.iloc[0]["revenue"] == 120


def test_saved_snapshots_report_headline_total_revenue() -> None:
    """Revenue rule regression: headline totals (Walmart total revenues, Chevron total revenues
    and other income); Apple keeps its contract-revenue tag."""
    latest = {t: load_snapshot(t).wide.iloc[-1]["revenue"] / 1e6 for t in ("WMT", "CVX", "AAPL")}
    assert latest == {"WMT": 713163, "CVX": 189031, "AAPL": 478834}

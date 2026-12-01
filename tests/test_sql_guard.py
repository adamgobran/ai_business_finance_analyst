"""SQL guard: valid queries pass, attack-style queries are rejected."""

import duckdb
import pandas as pd
import pytest

from analyst.sql_guard import SQLGuardError, validate
from analyst.store import DataStore, QueryError

COLS = ["region", "revenue", "order_date", "order"]


@pytest.mark.parametrize("sql", [
    "SELECT region, SUM(revenue) AS total FROM data GROUP BY region ORDER BY total DESC",
    "select count(*) from data;",
    "SELECT \"order\" FROM data WHERE region = 'x; DROP TABLE data' LIMIT 5",
    "SELECT r.region FROM data AS r WHERE r.revenue > (SELECT AVG(revenue) FROM data)",
    "SELECT date_trunc('month', order_date) AS m, SUM(revenue) FROM data GROUP BY 1",
    "SELECT * FROM (SELECT region FROM data) AS sub",
    "WITH x AS (SELECT 1) SELECT * FROM x",
    "WITH r AS (SELECT region, SUM(revenue) total FROM data GROUP BY region),\n"
    "  t AS (SELECT MAX(total) top FROM r) SELECT r.region FROM r, t WHERE r.total = t.top",
    "SELECT region r, SUM(revenue) \"Total Revenue\" FROM data d GROUP BY region",
    "SELECT d.region FROM data d JOIN data e ON d.region = e.region",
    "SELECT CASE WHEN revenue > 0 THEN 1 ELSE 0 END pos FROM data",
    "SELECT * FROM (SELECT region FROM data) sub",
    "SELECT SUM(revenue) FROM data WHERE EXTRACT(YEAR FROM order_date) = 2025",
    "SELECT SUBSTRING(region FROM 2) AS s FROM data",
])
def test_valid_queries_pass(sql: str) -> None:
    assert validate(sql, COLS)


@pytest.mark.parametrize("sql", [
    "DROP TABLE data",
    "DELETE FROM data",
    "INSERT INTO data VALUES (1)",
    "UPDATE data SET revenue = 0",
    "SELECT 1; DROP TABLE data",
    "SELECT 1; SELECT 2",
    "SELECT * FROM data -- comment",
    "SELECT * FROM data /* comment */",
    "ATTACH 'evil.db'",
    "COPY data TO 'out.csv'",
    "PRAGMA database_list",
    "SET enable_external_access = true",
    "INSTALL httpfs",
    "WITH RECURSIVE x AS (SELECT 1) SELECT * FROM x",
    "WITH x AS (DELETE FROM data) SELECT * FROM x",
    "WITH x AS (SELECT 1) DELETE FROM data",
    "WITH x AS (SELECT 1) SELECT * FROM duckdb_tables",
    "WITH duckdb_settings AS (SELECT 1) SELECT * FROM duckdb_settings()",
    "WITH select AS (SELECT 1) SELECT 1",
    "SELECT 1 x FROM x",
    "SELECT * FROM data d, read_csv x",
    "SELECT * FROM data d read_text('x')",
    "SELECT region getenv, getenv('HOME') FROM data",
    "SELECT * FROM read_csv('secrets.csv')",
    "SELECT * FROM read_csv_auto('C:/Windows/win.ini')",
    "SELECT * FROM 'secrets.csv'",
    "SELECT * FROM data, 'secrets.csv'",
    "SELECT * FROM \"read_text\"('x')",
    "SELECT getenv('ANTHROPIC_API_KEY')",
    "SELECT * FROM duckdb_settings()",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM other_table",
    "SELECT 1 AS duckdb_tables FROM duckdb_tables",
    "SELECT secret_column FROM data",
    "SELECT $$x$$",
    "SELECT * FROM glob('*')",
    "SELECT EXTRACT(YEAR FROM other_table.x) FROM data",
    "SELECT EXTRACT(YEAR FROM read_csv('x')) FROM data",
    "SELECT * FROM data WHERE region IN (SELECT EXTRACT(YEAR FROM order_date) FROM secrets)",
    "SELECT ((1)",
    "",
])
def test_attacks_rejected(sql: str) -> None:
    with pytest.raises(SQLGuardError):
        validate(sql, COLS)


def test_row_limit_enforced() -> None:
    assert validate("SELECT region FROM data", COLS, max_rows=10).endswith("LIMIT 10")
    assert validate("SELECT region FROM data LIMIT 99999", COLS, max_rows=10).endswith("LIMIT 10")
    assert validate("SELECT region FROM data LIMIT 3", COLS, max_rows=10).endswith("LIMIT 3")
    store = DataStore(pd.DataFrame({"region": ["a"] * 50, "revenue": range(50)}))
    assert len(store.run_sql("SELECT * FROM data", max_rows=7)) == 7


def test_store_blocks_file_access_even_without_guard() -> None:
    store = DataStore(pd.DataFrame({"a": [1]}))
    with pytest.raises(duckdb.Error):
        store.con.execute("SELECT * FROM read_csv('pyproject.toml')")


def test_valid_queries_run_in_duckdb() -> None:
    store = DataStore(pd.DataFrame({"region": ["a", "b"], "revenue": [1.0, 2.0],
                                    "order_date": pd.to_datetime(["2024-01-01"] * 2),
                                    "order": [1, 2]}))
    out = store.run_sql("WITH r AS (SELECT region, SUM(revenue) total FROM data GROUP BY region)"
                        " SELECT region FROM r ORDER BY total DESC")
    assert out["region"].tolist() == ["b", "a"]


def test_timeout_and_memory_limit() -> None:
    store = DataStore(pd.DataFrame({"x": range(3000)}), timeout=0.5)
    with pytest.raises(QueryError, match="longer than 0.5 seconds"):
        store.run_sql("SELECT COUNT(*) FROM data a, data b, data c")
    assert store.run_sql("SELECT COUNT(*) AS n FROM data")["n"][0] == 3000  # still usable
    small = DataStore(pd.DataFrame({"x": range(3000)}), memory_limit="20MB")
    with pytest.raises(QueryError, match="memory limit"):
        small.run_sql("SELECT COUNT(*) FROM (SELECT DISTINCT a.x * 100000 + b.x AS v, "
                      "CAST(a.x AS VARCHAR) || CAST(b.x AS VARCHAR) AS s FROM data a, data b) t")


def test_extract_year_on_large_date_column(retail: tuple) -> None:
    """Regression: EXTRACT on nanosecond timestamps returned wrong results in DuckDB."""
    df = retail[0]
    got = DataStore(df).run_sql(
        "SELECT SUM(revenue) AS r FROM data WHERE EXTRACT(YEAR FROM order_date) = 2025")
    assert got["r"][0] == pytest.approx(df.loc[df["order_date"].dt.year == 2025, "revenue"].sum())

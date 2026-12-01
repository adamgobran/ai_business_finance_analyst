"""SQL guard: valid queries pass, attack-style queries are rejected."""

import duckdb
import pandas as pd
import pytest

from analyst.sql_guard import SQLGuardError, validate
from analyst.store import DataStore

COLS = ["region", "revenue", "order_date", "order"]


@pytest.mark.parametrize("sql", [
    "SELECT region, SUM(revenue) AS total FROM data GROUP BY region ORDER BY total DESC",
    "select count(*) from data;",
    "SELECT \"order\" FROM data WHERE region = 'x; DROP TABLE data' LIMIT 5",
    "SELECT r.region FROM data AS r WHERE r.revenue > (SELECT AVG(revenue) FROM data)",
    "SELECT date_trunc('month', order_date) AS m, SUM(revenue) FROM data GROUP BY 1",
    "SELECT * FROM (SELECT region FROM data) AS sub",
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
    "WITH x AS (SELECT 1) SELECT * FROM x",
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

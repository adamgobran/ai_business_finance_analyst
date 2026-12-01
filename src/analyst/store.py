"""In-memory DuckDB holding the cleaned data as table `data`. All SQL passes sql_guard."""

import duckdb
import pandas as pd

from analyst.sql_guard import MAX_ROWS, validate

TABLE = "data"


class DataStore:
    """One cleaned DataFrame in a private, in-memory DuckDB database."""

    def __init__(self, df: pd.DataFrame) -> None:
        self.columns = [str(c) for c in df.columns]
        self.con = duckdb.connect(":memory:")
        self.con.register("_incoming", df)
        self.con.execute(f"CREATE TABLE {TABLE} AS SELECT * FROM _incoming")
        self.con.unregister("_incoming")
        # Defence in depth behind sql_guard: no file or network access, settings frozen.
        self.con.execute("SET enable_external_access = false")
        self.con.execute("SET lock_configuration = true")

    def run_sql(self, query: str, max_rows: int = MAX_ROWS) -> pd.DataFrame:
        """Validate `query` with sql_guard, run it, and return the result."""
        # ponytail: no query timeout yet; add duckdb interrupt on a timer before public launch.
        safe = validate(query, self.columns, TABLE, max_rows)
        return self.con.execute(safe).df()

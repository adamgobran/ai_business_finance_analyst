"""In-memory DuckDB holding the cleaned data as table `data`. All SQL passes sql_guard."""

import threading

import duckdb
import pandas as pd

from analyst.sql_guard import MAX_ROWS, validate

TABLE = "data"
TIMEOUT_SECONDS = 10.0
MEMORY_LIMIT = "256MB"


class QueryError(RuntimeError):
    """A validated query was stopped (too slow or too much memory); safe to show users."""


class DataStore:
    """One cleaned DataFrame in a private, in-memory DuckDB database."""

    def __init__(self, df: pd.DataFrame, timeout: float = TIMEOUT_SECONDS,
                 memory_limit: str = MEMORY_LIMIT) -> None:
        self.columns = [str(c) for c in df.columns]
        self.timeout = timeout
        self.memory_limit = memory_limit
        # Empty temp_directory: nothing spills to disk, so memory_limit is a hard cap.
        self.con = duckdb.connect(":memory:", config={"memory_limit": memory_limit,
                                                      "temp_directory": ""})
        # DuckDB 2.0.1 gives wrong EXTRACT() results on large TIMESTAMP_NS columns, so dates are
        # stored as standard TIMESTAMP (microseconds; no loss for business dates).
        ns = [c for c in df.columns if str(df[c].dtype) == "datetime64[ns]"]
        if ns:
            df = df.astype({c: "datetime64[us]" for c in ns})
        self.con.register("_incoming", df)
        self.con.execute(f"CREATE TABLE {TABLE} AS SELECT * FROM _incoming")
        self.con.unregister("_incoming")
        # Defence in depth behind sql_guard: no file or network access, settings frozen.
        self.con.execute("SET enable_external_access = false")
        self.con.execute("SET lock_configuration = true")

    def run_sql(self, query: str, max_rows: int = MAX_ROWS) -> pd.DataFrame:
        """Validate `query` with sql_guard, run it with a timeout, and return the result."""
        safe = validate(query, self.columns, TABLE, max_rows)
        cur = self.con.cursor()  # one cursor per query: safe across Streamlit threads
        timer = threading.Timer(self.timeout, cur.interrupt)
        timer.start()
        try:
            return cur.execute(safe).df()
        except duckdb.InterruptException as exc:
            raise QueryError(f"The query took longer than {self.timeout:g} seconds and was "
                             "stopped. Try a simpler query or a smaller selection.") from exc
        except duckdb.OutOfMemoryException as exc:
            raise QueryError(f"The query needed more than the {self.memory_limit} memory "
                             "limit and was stopped. Try a simpler query.") from exc
        finally:
            timer.cancel()
            cur.close()

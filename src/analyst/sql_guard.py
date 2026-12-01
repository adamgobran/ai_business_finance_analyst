"""Validate SQL before it runs: one read-only SELECT on the known table, with a row limit.

This is an allowlist, not a blocklist: every word in the query must be a known SQL keyword,
an allowed function, the table name, one of its columns, or an alias defined with AS.
Anything else (file readers, settings, other tables, comments, extra statements) is rejected.
"""

import re

MAX_ROWS = 1000

KEYWORDS = set("""
select from where group by order having limit offset as and or not in is null like ilike
between case when then else end distinct asc desc on join inner left right full outer cross
union all except intersect true false interval day days month months year years week weeks
quarter hour hours minute minutes second seconds date timestamp cast try_cast double integer
bigint varchar decimal float real numeric boolean over partition rows range preceding following
unbounded current row nulls first last filter
""".split())

FUNCTIONS = set("""
count sum avg min max round abs coalesce nullif date_trunc date_part extract strftime year month
day quarter week dayofweek dayname monthname lower upper trim length stddev stddev_samp
stddev_pop variance var_samp var_pop median quantile_cont percentile_cont mode greatest least
floor ceil ceiling ln log log10 exp sqrt power pow concat substr substring left right replace
strptime epoch rank row_number dense_rank percent_rank cume_dist lag lead ntile first_value
last_value sign corr covar_samp regr_slope count_if bool_and bool_or any_value
""".split())

TOKEN = re.compile(r"""
    (?P<string>'(?:[^']|'')*')
  | (?P<qident>"(?:[^"]|"")+")
  | (?P<ident>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<number>\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
  | (?P<op>::|<=|>=|<>|!=|\|\||[-+*/%(),.<>=])
  | (?P<space>\s+)
  | (?P<bad>.)
""", re.VERBOSE | re.DOTALL)

CLAUSES = {"select", "from", "where", "group", "having", "order", "limit", "on", "union",
           "except", "intersect"}
TRAILING_LIMIT = re.compile(r"\blimit\s+(\d+)(\s+offset\s+\d+)?\s*$", re.IGNORECASE)


class SQLGuardError(ValueError):
    """The query was rejected; the message says why."""


def validate(sql: str, columns: list[str], table: str = "data",
             max_rows: int = MAX_ROWS) -> str:
    """Return a safe version of `sql` (row limit enforced) or raise SQLGuardError."""
    query = sql.strip()
    if "--" in query or "/*" in query or "*/" in query:
        raise SQLGuardError("Comments are not allowed.")
    query = query.removesuffix(";").strip()
    tokens = _tokenize(query)
    if ";" in "".join(v for k, v in tokens if k != "string"):
        raise SQLGuardError("Only one statement is allowed.")
    if not tokens or tokens[0] != ("ident", "select"):
        raise SQLGuardError("Only SELECT queries are allowed.")
    allowed = KEYWORDS | FUNCTIONS | {table.lower()} | {c.lower() for c in columns}
    allowed |= {v for i, (k, v) in enumerate(tokens[1:], 1)
                if k in ("ident", "qident") and tokens[i - 1] == ("ident", "as")}
    _check_words(tokens, allowed, table.lower())
    return _limit(query, max_rows)


def _tokenize(query: str) -> list[tuple[str, str]]:
    """Split into (kind, value) tokens; identifiers are lower-cased, spaces dropped."""
    out: list[tuple[str, str]] = []
    for m in TOKEN.finditer(query):
        kind, value = m.lastgroup or "bad", m.group()
        if kind == "bad":
            if value == ";":
                out.append(("op", ";"))
                continue
            raise SQLGuardError(f"Character not allowed: {value!r}")
        if kind == "space":
            continue
        if kind == "ident":
            value = value.lower()
        elif kind == "qident":
            value = value[1:-1].replace('""', '"').lower()
        out.append((kind, value))
    return out


def _check_words(tokens: list[tuple[str, str]], allowed: set[str], table: str) -> None:
    clause: dict[int, str] = {}
    depth = 0
    for i, (kind, value) in enumerate(tokens):
        if value == "(" and kind == "op":
            depth += 1
        elif value == ")" and kind == "op":
            clause.pop(depth, None)
            depth -= 1
            if depth < 0:
                raise SQLGuardError("Unbalanced parentheses.")
        elif kind == "ident" and value in CLAUSES:
            clause[depth] = value
        if kind in ("ident", "qident") and value not in allowed:
            raise SQLGuardError(f"Unknown or forbidden name: '{value}'.")
        is_call = i + 1 < len(tokens) and tokens[i + 1] == ("op", "(")
        if kind in ("ident", "qident") and is_call and value not in FUNCTIONS | KEYWORDS:
            raise SQLGuardError(f"Function not allowed: '{value}'.")
        if clause.get(depth) == "from":
            if kind == "string":
                raise SQLGuardError("Reading files or text as a table is not allowed.")
            is_alias = i > 0 and tokens[i - 1] == ("ident", "as")
            if (kind == "qident" or (kind == "ident" and value not in KEYWORDS)) \
                    and value != table and not is_alias:
                raise SQLGuardError(f"Only the table '{table}' can be queried.")
    if depth:
        raise SQLGuardError("Unbalanced parentheses.")


def _limit(query: str, max_rows: int) -> str:
    """Cap an existing final LIMIT, or append one."""
    m = TRAILING_LIMIT.search(query)
    if m:
        n = min(int(m.group(1)), max_rows)
        return f"{query[:m.start()]}LIMIT {n}{m.group(2) or ''}"
    return f"{query}\nLIMIT {max_rows}"

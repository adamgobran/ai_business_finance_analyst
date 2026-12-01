"""Validate SQL before it runs: one read-only SELECT on the known table, with a row limit.

This is an allowlist, not a blocklist: every word in the query must be a known SQL keyword,
an allowed function, the table name, one of its columns, a WITH (CTE) name, or an alias
(with or without AS). Anything else (file readers, settings, other tables, comments, extra
statements) is rejected. A leading `WITH name AS (SELECT ...), ... SELECT ...` is allowed;
WITH RECURSIVE and WITH inside subqueries are not.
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
# A word right after one of these and before an ALIAS_END is an alias written without AS.
ALIAS_END = CLAUSES | {"join", "inner", "left", "right", "full", "cross", "window"}
# Functions whose arguments use FROM as a keyword, e.g. EXTRACT(YEAR FROM order_date).
FROM_ARG_FUNCTIONS = {"extract", "trim", "substring"}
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
    if not tokens or tokens[0] not in (("ident", "select"), ("ident", "with")):
        raise SQLGuardError("Only SELECT queries are allowed.")
    ctes = _cte_names(tokens)
    tables = {table.lower()} | ctes
    alias_defs = {i for i in range(1, len(tokens)) if _defines_alias(tokens, i)}
    allowed = KEYWORDS | FUNCTIONS | tables | {c.lower() for c in columns}
    allowed |= {tokens[i][1] for i in alias_defs} | ({"with"} if ctes else set())
    _check_words(tokens, allowed, tables, alias_defs)
    return _limit(query, max_rows)


def _cte_names(tokens: list[tuple[str, str]]) -> set[str]:
    """Names defined by a leading `WITH a AS (SELECT ...), b AS (...) SELECT`."""
    if tokens[0] != ("ident", "with"):
        return set()
    names: set[str] = set()
    i = 1
    while True:
        ok = (i + 3 < len(tokens) and tokens[i][0] in ("ident", "qident")
              and tokens[i][1] not in KEYWORDS | FUNCTIONS
              and tokens[i + 1:i + 4] == [("ident", "as"), ("op", "("), ("ident", "select")])
        if not ok:
            raise SQLGuardError("WITH must look like: WITH name AS (SELECT ...) SELECT ...")
        names.add(tokens[i][1])
        i = _after_parens(tokens, i + 2)
        if i < len(tokens) and tokens[i] == ("op", ","):
            i += 1
        elif i < len(tokens) and tokens[i] == ("ident", "select"):
            return names
        else:
            raise SQLGuardError("WITH must be followed by a SELECT.")


def _after_parens(tokens: list[tuple[str, str]], start: int) -> int:
    """Index just after the ')' matching the '(' at `start`."""
    depth = 0
    for i in range(start, len(tokens)):
        if tokens[i] == ("op", "("):
            depth += 1
        elif tokens[i] == ("op", ")"):
            depth -= 1
            if depth == 0:
                return i + 1
    raise SQLGuardError("Unbalanced parentheses.")


def _defines_alias(tokens: list[tuple[str, str]], i: int) -> bool:
    """True if tokens[i] names an alias: after AS, or written without AS (`SUM(x) total`)."""
    kind, value = tokens[i]
    if kind not in ("ident", "qident") or (kind == "ident" and value in KEYWORDS | FUNCTIONS):
        return False
    prev = tokens[i - 1]
    if prev == ("ident", "as"):
        return i + 1 >= len(tokens) or tokens[i + 1] != ("op", "(")
    after_value = (prev in (("op", ")"), ("ident", "end")) or prev[0] in ("number", "string")
                   or prev[0] == "qident"
                   or (prev[0] == "ident" and prev[1] not in KEYWORDS | FUNCTIONS))
    nxt = tokens[i + 1] if i + 1 < len(tokens) else None
    ends = nxt is None or nxt in (("op", ","), ("op", ")")) or (
        nxt[0] == "ident" and nxt[1] in ALIAS_END)
    return after_value and ends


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


def _check_words(tokens: list[tuple[str, str]], allowed: set[str], tables: set[str],
                 alias_defs: set[int]) -> None:
    clause: dict[int, str] = {}
    from_arg: set[int] = set()  # depths opened by EXTRACT( / TRIM( / SUBSTRING(
    depth = 0
    for i, (kind, value) in enumerate(tokens):
        if value == "(" and kind == "op":
            depth += 1
            from_arg.discard(depth)
            if i and tokens[i - 1] in {("ident", f) for f in FROM_ARG_FUNCTIONS}:
                from_arg.add(depth)
        elif value == ")" and kind == "op":
            clause.pop(depth, None)
            depth -= 1
            if depth < 0:
                raise SQLGuardError("Unbalanced parentheses.")
        elif kind == "ident" and value in CLAUSES and not (value == "from"
                                                             and depth in from_arg):
            clause[depth] = value
        if kind in ("ident", "qident") and value not in allowed:
            raise SQLGuardError(f"Unknown or forbidden name: '{value}'.")
        is_call = i + 1 < len(tokens) and tokens[i + 1] == ("op", "(")
        if kind in ("ident", "qident") and is_call and value not in FUNCTIONS | KEYWORDS:
            raise SQLGuardError(f"Function not allowed: '{value}'.")
        if clause.get(depth) == "from":
            if kind == "string":
                raise SQLGuardError("Reading files or text as a table is not allowed.")
            is_name = kind == "qident" or (kind == "ident" and value not in KEYWORDS)
            if is_name and value not in tables and i not in alias_defs:
                raise SQLGuardError("Only the data table (or a WITH name) can be queried.")
    if depth:
        raise SQLGuardError("Unbalanced parentheses.")


def _limit(query: str, max_rows: int) -> str:
    """Cap an existing final LIMIT, or append one."""
    m = TRAILING_LIMIT.search(query)
    if m:
        n = min(int(m.group(1)), max_rows)
        return f"{query[:m.start()]}LIMIT {n}{m.group(2) or ''}"
    return f"{query}\nLIMIT {max_rows}"

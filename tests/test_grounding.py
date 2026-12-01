"""Grounding check: numbers must come from the result table (rounding/percentages allowed)."""

import pandas as pd

from analyst.grounding import parse_numbers, table_columns, table_dates, unsupported_numbers

TABLE = pd.DataFrame({"region": ["North", "South"], "revenue": [1234567.891, 400000.0],
                      "month": pd.to_datetime(["2024-08-01", "2024-09-01"])})


def bad(text: str, context: str = "") -> list[str]:
    return unsupported_numbers(text, table_columns(TABLE), context, table_dates(TABLE))


def test_exact_and_rounded_numbers_pass() -> None:
    assert bad("North had revenue of 1,234,567.89 and South 400,000.") == []
    assert bad("North had about $1.2 million, South $400k.") == []
    assert bad("North: 1234568.") == []


def test_percentages_derived_from_the_table_pass() -> None:
    assert bad("North is 75.5% of the total.") == []  # 1234567.89 / 1634567.89
    assert bad("North is 208.6% higher than South.") == []  # (a - b) / b
    assert bad("North is 308.6 percent of South.") == []  # a / b


def test_dates_and_context_numbers_pass() -> None:
    assert bad("In August 2024 (2024-08-01) North led.") == []
    assert bad("The top 2 regions in 2023.", context="top 2 regions in 2023") == []


def test_invented_numbers_fail() -> None:
    assert bad("North had revenue of 1,300,000.") == ["1,300,000"]
    assert bad("Total revenue was 1,634,567.89.") == ["1,634,567.89"]  # a sum: not allowed
    assert bad("North grew 12%.") == ["12%"]
    assert bad("On 2024-12-25 sales peaked.") == ["2024-12-25"]
    assert bad("North had about 1.3 million.") == ["1.3 million"]


def test_wrong_rounding_fails() -> None:
    assert bad("North: 1,234,567.") == ["1,234,567"]  # truncated, not rounded


def test_parse_numbers() -> None:
    parsed = parse_numbers("Sales of $1.5M, -3 units, 12% and Q3.")
    assert [(v, p) for _, v, _, p in parsed] == [(1.5e6, False), (-3.0, False), (12.0, True)]

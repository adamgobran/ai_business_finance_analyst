"""Cleaning: each rule, the report, and detection of the defects listed in docs/sample_data.md."""

import pandas as pd

from analyst.cleaning import CleaningReport, clean, snake_case


def steps(report: CleaningReport, action: str) -> dict[str | None, int]:
    return {s.column: s.count for s in report.steps if s.action == action}


def test_snake_case() -> None:
    assert snake_case(" Order Date ") == "order_date"
    assert snake_case("OrderDate") == "order_date"
    assert snake_case("Revenue ($)") == "revenue"


def test_rules_on_small_table() -> None:
    raw = pd.DataFrame({
        "Region": [" north", "North", "NORTH ", "South", None, "South"],
        "Amount": ["$1,200.50", "10", "20", "30", "40", "30"],
        "When": ["2024-01-31", "31/01/2024", "2024-02-01", "2024-02-02", "2024-02-03",
                 "2024-02-02"],
    })
    original = raw.copy()
    df, report = clean(raw)
    pd.testing.assert_frame_equal(raw, original)  # input untouched
    assert list(df.columns) == ["region", "amount", "when"]
    assert df["amount"].iloc[0] == 1200.5
    assert df["when"].iloc[1] == pd.Timestamp("2024-01-31")
    assert set(df["region"]) == {"North", "South", "Unknown"}
    assert len(df) == 5  # one exact duplicate removed
    assert steps(report, "Removed duplicate rows") == {None: 1}
    assert steps(report, "Converted text to numbers") == {"amount": 1}
    assert steps(report, "Filled missing values") == {"region": 1}


def test_leading_zero_codes_stay_text() -> None:
    df, _ = clean(pd.DataFrame({"zip": ["01234", "02345", "12345"]}))
    assert df["zip"].tolist() == ["01234", "02345", "12345"]


def test_sample_defects_are_detected(retail: tuple, retail_raw: pd.DataFrame) -> None:
    df, report = retail
    assert len(retail_raw) == 19_932
    assert steps(report, "Removed duplicate rows") == {None: 60}
    assert len(df) == 19_872 and df["order_id"].is_unique
    assert steps(report, "Converted text to numbers")["revenue"] >= 200
    assert steps(report, "Inconsistent date formats")["order_date"] >= 6_092
    assert df["order_date"].notna().all()
    assert set(df["region"]) == {"North", "South", "East", "West", "Unknown"}
    assert set(df["category"]) == {"Electronics", "Home", "Clothing", "Sports"}
    assert steps(report, "Left missing values") == {"customer_id": 397, "discount": 397}
    assert steps(report, "Filled missing values") == {"region": 397}
    assert 80 < report.quality_score < 100


def test_sample_anomalies_present(retail: tuple) -> None:
    df = retail[0]
    daily = df.groupby("order_date").size()
    assert daily.idxmax() == pd.Timestamp("2024-08-14")
    assert daily["2025-04-09"] < 0.3 * daily["2025-04-01":"2025-04-20"].median()
    days = pd.date_range("2025-05-01", "2025-07-31")
    west = df[df["region"] == "West"].groupby("order_date").size().reindex(days, fill_value=0)
    window = west["2025-06-02":"2025-06-15"]
    assert window.mean() < 0.3 * west.drop(window.index).mean()


def test_messy_european_file() -> None:
    from pathlib import Path

    from analyst.loader import load_path

    loaded = load_path(Path(__file__).parent / "data" / "messy_european.csv")
    assert loaded.delimiter == ";" and loaded.encoding == "utf-8-sig"
    assert list(loaded.df.columns)[0] == "Datum"  # BOM removed
    df, report = clean(loaded.df)
    assert df["umsatz"].tolist() == [1234.56, 87.5, 12.0, 2500.0, 1000000.99, -3.1]
    assert df["menge"].tolist() == [1.5, 2.0, 3.25, 0.5, 10.0, 4.0]
    assert df["gewicht"].tolist() == [1234, 2500, 750, 1000, 12345, 500]  # thousands dots
    assert df["datum"].iloc[0] == pd.Timestamp("2024-01-03")
    assert set(df["region"].dropna()) == {"Nord", "Süd", "Ost"}
    fmt = {s.column: s.detail for s in report.steps if s.action == "Number format"}
    assert set(fmt) == {"umsatz", "menge", "gewicht"}
    assert fmt["umsatz"].startswith("Read as '1.234,56'")
    assert "ambiguous" in fmt["gewicht"] and "other columns" in fmt["gewicht"]


def test_number_format_per_column() -> None:
    df, report = clean(pd.DataFrame({"us": ["1,234.56", "0.5", "1,000"],
                                     "eu": ["1,5", "2,25", "1.000,5"],
                                     "plain": ["1.234", "2.5", "3"]}))
    assert df["us"].tolist() == [1234.56, 0.5, 1000.0]
    assert df["eu"].tolist() == [1.5, 2.25, 1000.5]
    assert df["plain"].tolist() == [1.234, 2.5, 3.0]  # '2.5' only fits decimal point
    details = " ".join(s.detail for s in report.steps if s.action == "Number format")
    assert "e.g. '1,234.56'" in details and "e.g. '1,5'" in details


def test_true_false_text_becomes_boolean() -> None:
    df, _ = clean(pd.DataFrame({"n": [1, 2, 3], "churned": ["True", "false", "TRUE"]}))
    assert df["churned"].tolist() == [True, False, True]

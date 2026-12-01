"""Loader: formats, delimiters, encodings and limits."""

import io

import pandas as pd
import pytest

from analyst import loader
from analyst.loader import LoadError, load_bytes


def test_semicolon_and_cp1252() -> None:
    data = "city;amount\nKöln;10\nMünchen;20\n".encode("cp1252")
    r = load_bytes(data, "x.csv")
    assert r.delimiter == ";" and r.encoding == "cp1252"
    assert list(r.df["city"]) == ["Köln", "München"]


def test_utf8_bom_and_tab() -> None:
    r = load_bytes("﻿a\tb\n1\t2\n".encode(), "x.tsv")
    assert list(r.df.columns) == ["a", "b"] and r.delimiter == "\t"


def test_excel_lists_sheets_and_defaults_to_first() -> None:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        pd.DataFrame({"a": [1, 2]}).to_excel(w, sheet_name="First", index=False)
        pd.DataFrame({"b": [3]}).to_excel(w, sheet_name="Second", index=False)
    r = load_bytes(buf.getvalue(), "book.xlsx")
    assert r.sheets == ["First", "Second"] and r.sheet == "First"
    assert list(load_bytes(buf.getvalue(), "book.xlsx", "Second").df.columns) == ["b"]
    with pytest.raises(LoadError, match="not found"):
        load_bytes(buf.getvalue(), "book.xlsx", "Nope")


@pytest.mark.parametrize("data,name,msg", [
    (b"", "x.csv", "empty"),
    (b"a,b\n1,2\n", "x.pdf", "Unsupported"),
    (b"not really excel", "x.xlsx", "Excel"),
    (b"a,b\n", "x.csv", "No data"),
])
def test_bad_files_give_friendly_errors(data: bytes, name: str, msg: str) -> None:
    with pytest.raises(LoadError, match=msg):
        load_bytes(data, name)


def test_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loader, "MAX_BYTES", 10)
    with pytest.raises(LoadError, match="The limit is"):
        load_bytes(b"a,b\n1,2\n3,4\n", "x.csv")
    monkeypatch.setattr(loader, "MAX_BYTES", 10**6)
    monkeypatch.setattr(loader, "MAX_ROWS", 2)
    with pytest.raises(LoadError, match="rows"):
        load_bytes(b"a\n1\n2\n3\n", "x.csv")


NL = bytes([10])


def test_public_mode_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    assert loader.limits() == (20 * 1024 * 1024, 200_000)
    monkeypatch.setenv("DEMO_PUBLIC", "1")
    assert loader.limits() == (5 * 1024 * 1024, 50_000)
    with pytest.raises(LoadError, match="5 MB"):
        load_bytes(b"a" + NL + (b"1" + NL) * (3 * 1024 * 1024), "x.csv")

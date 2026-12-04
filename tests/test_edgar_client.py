"""EDGAR client with a fake opener: no network."""

import io
import json
import urllib.error

import pytest

from analyst.finance.edgar_client import (
    CompanyNotFound,
    EdgarClient,
    EdgarUnavailable,
    match_companies,
)

ROWS = [{"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
        {"cik_str": 2, "ticker": "APLE", "title": "Apple Hospitality REIT, Inc."},
        {"cik_str": 789019, "ticker": "MSFT", "title": "MICROSOFT CORP"}]


def http_error(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("u", code, "x", {}, io.BytesIO(b""))  # type: ignore[arg-type]


def make(opener, tmp_path):
    return EdgarClient("Test test@example.com", tmp_path, opener, sleep=lambda s: None)


def test_match_by_ticker_then_name() -> None:
    assert [c.ticker for c in match_companies(ROWS, "aapl")] == ["AAPL"]
    assert [c.ticker for c in match_companies(ROWS, "apple")] == ["AAPL", "APLE"]
    assert [c.ticker for c in match_companies(ROWS, "micro corp")] == ["MSFT"]
    assert match_companies(ROWS, "zzzz") == [] and match_companies(ROWS, "  ") == []


def test_user_agent_is_sent_and_required(tmp_path) -> None:
    seen = []

    def opener(req, timeout):
        seen.append((req.get_header("User-agent"), timeout))
        return json.dumps({"0": ROWS[0]}).encode()

    assert make(opener, tmp_path).search("AAPL")[0].cik == 320193
    assert seen == [("Test test@example.com", 20.0)]
    with pytest.raises(EdgarUnavailable):
        EdgarClient("  ", tmp_path)


def test_disk_cache_avoids_second_request(tmp_path) -> None:
    calls = []

    def opener(req, timeout):
        calls.append(1)
        return b'{"cik": 1}'

    c = make(opener, tmp_path)
    c.company_facts(1)
    c.company_facts(1)
    assert len(calls) == 1


def test_retries_then_gives_friendly_error(tmp_path) -> None:
    calls = []

    def opener(req, timeout):
        calls.append(1)
        raise http_error(503)

    with pytest.raises(EdgarUnavailable, match="could not be reached"):
        make(opener, tmp_path).company_facts(1)
    assert len(calls) == 4  # first try + 3 retries


def test_retry_succeeds_after_timeout(tmp_path) -> None:
    answers = [TimeoutError(), b'{"ok": 1}']

    def opener(req, timeout):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a

    assert make(opener, tmp_path).company_facts(1)[0] == {"ok": 1}


def test_404_is_company_not_found(tmp_path) -> None:
    def opener(req, timeout):
        raise http_error(404)

    with pytest.raises(CompanyNotFound):
        make(opener, tmp_path).company_facts(1)


def test_stale_cache_used_when_edgar_down(tmp_path) -> None:
    import os
    import time

    c = make(lambda r, t: b'{"cik": 7}', tmp_path)
    c.company_facts(7)
    old = time.time() - 3 * 24 * 3600
    os.utime(tmp_path / "facts_7.json", (old, old))

    def down(req, timeout):
        raise TimeoutError()

    assert make(down, tmp_path).company_facts(7)[0] == {"cik": 7}


@pytest.mark.live
def test_live_search_apple() -> None:
    from dotenv import load_dotenv

    load_dotenv()
    client = EdgarClient.from_env()
    assert client and client.search("AAPL")[0].name.startswith("Apple")

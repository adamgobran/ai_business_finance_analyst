"""SEC EDGAR client: company search and XBRL company facts.

Facts confirmed in the SEC developer pages (Dec 2026): the SEC asks automated clients to declare a
User-Agent ("Name contact@email"); the fair-access limit is 10 requests/second in total, and
exceeding it can get an IP throttled for a while; no API key is needed. The JSON field names were
checked against live responses. This client stays far below the limit (4 requests/second), has a
timeout, retries with backoff, and caches every response on disk.
"""

import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
MIN_INTERVAL = 0.25  # seconds between requests: 4/s, well under the SEC limit of 10/s
TIMEOUT = 20.0
RETRIES = 3
BACKOFF = 1.5  # seconds, doubled on each retry
FACTS_TTL = 24 * 3600
TICKERS_TTL = 7 * 24 * 3600
MAX_MATCHES = 10
DEFAULT_CACHE = Path(__file__).resolve().parents[3] / "data" / "cache" / "edgar"

_rate_lock = threading.Lock()
_last_request = [0.0]  # shared by all clients in this process: the SEC limit is per user


class EdgarError(RuntimeError):
    """Base class; the message is friendly and safe to show to users."""


class EdgarUnavailable(EdgarError):
    """EDGAR could not be reached (or no User-Agent is configured)."""


class CompanyNotFound(EdgarError):
    """No US SEC registrant matched the search."""


@dataclass(frozen=True)
class CompanyRef:
    """A search hit from the SEC ticker file."""

    cik: int
    ticker: str
    name: str


def match_companies(rows: list[dict], query: str, limit: int = MAX_MATCHES) -> list[CompanyRef]:
    """Rank rows ({cik_str, ticker, title}) against a ticker or name: exact ticker first, then
    names starting with the query, then names containing every word."""
    q = " ".join(query.casefold().split())
    if not q:
        return []
    words, scored = q.split(), []
    for r in rows:
        ticker, name = str(r["ticker"]).casefold(), str(r["title"]).casefold()
        if ticker == q:
            rank = 0
        elif name.startswith(q):
            rank = 1
        elif all(w in name for w in words):
            rank = 2
        else:
            continue
        scored.append((rank, len(name), CompanyRef(int(r["cik_str"]), str(r["ticker"]).upper(),
                                              str(r["title"]))))
    return [c for _, _, c in sorted(scored, key=lambda t: t[:2])][:limit]


def _urlopen(req: urllib.request.Request, timeout: float) -> bytes:
    """The one place that touches the network (tests replace or block it)."""
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - fixed https URLs
        return resp.read()


class EdgarClient:
    """Fetches EDGAR JSON with a User-Agent, rate limit, timeout, retries and a disk cache."""

    def __init__(self, user_agent: str, cache_dir: Path | None = DEFAULT_CACHE,
                 opener: Callable[[urllib.request.Request, float], bytes] = _urlopen,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if not user_agent.strip():
            raise EdgarUnavailable("No SEC_USER_AGENT is configured, so live EDGAR requests are "
                                   "off. Saved snapshots are used instead.")
        self.user_agent, self.cache_dir = user_agent.strip(), cache_dir
        self._opener, self._sleep = opener, sleep
        self.requests_made = 0

    @classmethod
    def from_env(cls, **kwargs) -> "EdgarClient | None":
        """A client using SEC_USER_AGENT from the environment, or None when it is not set."""
        ua = os.environ.get("SEC_USER_AGENT", "").strip()
        return cls(ua, **kwargs) if ua else None

    def search(self, query: str) -> list[CompanyRef]:
        """Companies matching a ticker or name. Empty list when nothing matches."""
        data, _ = self._get(TICKERS_URL, "company_tickers", TICKERS_TTL)
        return match_companies(list(data.values()), query)

    def company_facts(self, cik: int) -> tuple[dict, date]:
        """Raw XBRL company facts and the date they were downloaded. Raises CompanyNotFound."""
        return self._get(FACTS_URL.format(cik=cik), f"facts_{cik}", FACTS_TTL)

    def submissions(self, cik: int) -> tuple[dict, date]:
        """Company metadata (name, SIC industry, fiscal year end) and its download date."""
        return self._get(SUBMISSIONS_URL.format(cik=cik), f"sub_{cik}", FACTS_TTL)

    def _get(self, url: str, name: str, ttl: float) -> tuple[dict, date]:
        path = self.cache_dir / f"{name}.json" if self.cache_dir else None
        if path and path.exists() and time.time() - path.stat().st_mtime < ttl:
            return json.loads(path.read_text(encoding="utf-8")), _mtime(path)
        try:
            body = self._fetch(url)
        except EdgarUnavailable:
            if path and path.exists():  # stale cache beats no data; the date is shown to users
                return json.loads(path.read_text(encoding="utf-8")), _mtime(path)
            raise
        data = json.loads(body)
        if path:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
            except OSError:
                pass  # read-only disk: caching is only an optimisation
        return data, date.today()

    def _fetch(self, url: str) -> bytes:
        req = urllib.request.Request(url, headers={"User-Agent": self.user_agent,
                                                   "Accept-Encoding": "identity"})
        delay = BACKOFF
        for attempt in range(RETRIES + 1):
            with _rate_lock:
                wait = _last_request[0] + MIN_INTERVAL - time.monotonic()
                if wait > 0:
                    self._sleep(wait)
                _last_request[0] = time.monotonic()
            self.requests_made += 1
            try:
                return self._opener(req, TIMEOUT)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    raise CompanyNotFound("EDGAR has no financial data for this company "
                                          "(it may not file annual reports with XBRL).") from exc
                if exc.code not in (403, 429, 500, 502, 503, 504):
                    raise EdgarUnavailable(f"EDGAR returned an error (HTTP {exc.code}).") from exc
            except (urllib.error.URLError, TimeoutError, OSError):
                pass
            if attempt < RETRIES:
                self._sleep(delay)
                delay *= 2
        raise EdgarUnavailable("SEC EDGAR could not be reached or is limiting requests right "
                               "now. Please try again later; saved snapshots still work.")


def _mtime(path: Path) -> date:
    return date.fromtimestamp(path.stat().st_mtime)

"""Shared fixtures: the sample datasets, loaded and cleaned once per test session."""

from pathlib import Path

import pandas as pd
import pytest

from analyst.cleaning import CleaningReport, clean
from analyst.loader import load_path

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample"


@pytest.fixture(scope="session")
def retail_raw() -> pd.DataFrame:
    return load_path(SAMPLE / "retail_sales.csv").df


@pytest.fixture(scope="session")
def retail(retail_raw: pd.DataFrame) -> tuple[pd.DataFrame, CleaningReport]:
    return clean(retail_raw)


@pytest.fixture(scope="session")
def saas() -> tuple[pd.DataFrame, CleaningReport]:
    return clean(load_path(SAMPLE / "saas_subscriptions.csv").df)


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """No test may use the real API key or the internet: blank the key, default to no provider.

    An empty GEMINI_API_KEY also stops the app's load_dotenv() from reading the real one."""
    from analyst import llm

    monkeypatch.setenv("GEMINI_API_KEY", "")
    monkeypatch.setattr(llm, "get_provider", lambda: None)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """Tests never touch the network. A test marked `live` may (skipped unless --live)."""
    if request.node.get_closest_marker("live"):
        return
    monkeypatch.setenv("SEC_USER_AGENT", "")

    def blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access in a test")

    monkeypatch.setattr("analyst.finance.edgar_client._urlopen", blocked)


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--live", action="store_true", help="also run tests that use SEC EDGAR")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--live"):
        return
    skip = pytest.mark.skip(reason="live EDGAR test: run with --live")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)

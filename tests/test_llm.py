"""LLM layer: FakeProvider, Gemini error mapping (no network), missing key, usage limits."""

from datetime import date, timedelta

import pytest
from google.genai import errors

from analyst import llm
from analyst.llm import (
    EmptyResponseError,
    FakeProvider,
    MissingKeyError,
    ProviderError,
    RateLimitError,
)
from analyst.llm.gemini import GeminiProvider
from analyst.usage import DailyLimit, env_int

REAL_GET_PROVIDER = llm.get_provider  # bound before the autouse fixture patches it
FAKE_KEY = "test-key-not-real"


def test_fake_provider_scripts_and_records() -> None:
    fake = FakeProvider(["a", RateLimitError("slow down")])
    assert fake.generate("sys", "p1") == "a"
    with pytest.raises(RateLimitError):
        fake.generate("sys", "p2")
    with pytest.raises(EmptyResponseError):
        fake.generate("sys", "p3")
    assert [c[1] for c in fake.calls] == ["p1", "p2", "p3"]


def test_missing_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "  ")
    assert REAL_GET_PROVIDER() is None
    with pytest.raises(MissingKeyError, match="GEMINI_API_KEY"):
        GeminiProvider()


def test_model_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODEL", "some-model")
    assert GeminiProvider(api_key=FAKE_KEY).model == "some-model"
    monkeypatch.delenv("LLM_MODEL")
    assert GeminiProvider(api_key=FAKE_KEY).model == llm.DEFAULT_MODEL


class _Models:
    def __init__(self, outcome: object) -> None:
        self.outcome = outcome

    def generate_content(self, **_: object) -> object:
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


class _Reply:
    def __init__(self, text: str | None) -> None:
        self.text = text


def _provider(outcome: object) -> GeminiProvider:
    p = GeminiProvider(api_key=FAKE_KEY, model="m")
    p._client = type("C", (), {"models": _Models(outcome)})()
    return p


@pytest.mark.parametrize("outcome,error", [
    (errors.ClientError(429, {"error": {"message": "quota"}}), RateLimitError),
    (errors.ClientError(403, {"error": {"message": "denied"}}), MissingKeyError),
    (errors.ClientError(404, {"error": {"message": "no model"}}), ProviderError),
    (errors.ServerError(503, {"error": {"message": "busy"}}), ProviderError),
    (ConnectionError("network down"), ProviderError),
    (_Reply(""), EmptyResponseError),
    (_Reply(None), EmptyResponseError),
])
def test_gemini_errors_are_friendly(outcome: object, error: type) -> None:
    with pytest.raises(error) as info:
        _provider(outcome).generate("sys", "prompt")
    assert FAKE_KEY not in str(info.value)


def test_gemini_returns_text() -> None:
    assert _provider(_Reply("hello")).generate("sys", "prompt") == "hello"


def test_daily_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    limit = DailyLimit(2)
    assert limit.try_use() and limit.try_use()
    assert not limit.try_use() and limit.used == 2
    limit._day = date.today() - timedelta(days=1)  # a new day resets the count
    assert limit.try_use() and limit.used == 1
    monkeypatch.setenv("X_LIMIT", "nope")
    assert env_int("X_LIMIT", 7) == 7
    monkeypatch.setenv("X_LIMIT", "3")
    assert env_int("X_LIMIT", 7) == 3

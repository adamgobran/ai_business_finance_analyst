"""LLM providers. One method: generate(system, prompt) -> text. The LLM never computes numbers.

Errors are LLMError subclasses whose message is safe to show to users (never contains a key).
"""

import os
from collections.abc import Callable
from typing import Protocol

DEFAULT_MODEL = "gemini-3.5-flash-lite"


class LLMError(RuntimeError):
    """The LLM could not answer; the message is friendly and safe to show."""


class MissingKeyError(LLMError):
    """No API key is configured."""


class RateLimitError(LLMError):
    """The provider's free quota or rate limit was hit."""


class ProviderError(LLMError):
    """Network problem or provider-side error."""


class EmptyResponseError(LLMError):
    """The provider returned nothing usable."""


class Provider(Protocol):
    """Anything that turns a system instruction and a prompt into text."""

    name: str

    def generate(self, system: str, prompt: str) -> str:
        """Return the model's text answer, or raise LLMError."""
        ...


class FakeProvider:
    """Scripted provider for tests: returns responses in order; an exception item is raised."""

    name = "fake"

    def __init__(self, responses: list[str | Exception] | Callable[[str, str], str]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, str]] = []

    def generate(self, system: str, prompt: str) -> str:
        self.calls.append((system, prompt))
        if callable(self.responses):
            return self.responses(system, prompt)
        if not self.responses:
            raise EmptyResponseError("The AI returned an empty answer.")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def get_provider() -> Provider | None:
    """The configured provider, or None when no key is set (the app then runs in demo mode)."""
    if not os.environ.get("GEMINI_API_KEY", "").strip():
        return None
    from analyst.llm.gemini import GeminiProvider

    return GeminiProvider()

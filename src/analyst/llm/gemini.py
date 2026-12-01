"""Gemini provider using Google's official `google-genai` SDK."""

import os

from google import genai
from google.genai import errors, types

from analyst.llm import (
    DEFAULT_MODEL,
    EmptyResponseError,
    LLMError,
    MissingKeyError,
    ProviderError,
    RateLimitError,
)

TIMEOUT_MS = 30_000


class GeminiProvider:
    """Calls Gemini with temperature 0. Model from LLM_MODEL, key from GEMINI_API_KEY."""

    def __init__(self, api_key: str | None = None, model: str | None = None) -> None:
        key = (api_key or os.environ.get("GEMINI_API_KEY", "")).strip()
        if not key:
            raise MissingKeyError("No Gemini API key is set, so AI answers are off. "
                                  "Add GEMINI_API_KEY to .env (see README).")
        self.model = model or os.environ.get("LLM_MODEL", "").strip() or DEFAULT_MODEL
        self.name = f"gemini ({self.model})"
        self._client = genai.Client(api_key=key,
                                    http_options=types.HttpOptions(timeout=TIMEOUT_MS))

    def generate(self, system: str, prompt: str) -> str:
        """One call; provider errors become friendly LLMErrors."""
        try:
            response = self._client.models.generate_content(
                model=self.model, contents=prompt,
                config=types.GenerateContentConfig(system_instruction=system, temperature=0))
            text = response.text
        except errors.APIError as exc:
            raise _friendly(exc) from None  # `from None`: never chain details that could leak
        except ValueError as exc:  # e.g. a blocked response with no text
            raise EmptyResponseError("The AI returned an empty answer.") from exc
        except Exception as exc:  # noqa: BLE001 - network errors come from several libraries
            raise ProviderError("Could not reach the AI service (network problem). "
                                "Please try again.") from exc
        if not text or not text.strip():
            raise EmptyResponseError("The AI returned an empty answer.")
        return text


def _friendly(exc: errors.APIError) -> LLMError:
    if exc.code == 429:
        return RateLimitError("The AI's free usage limit was reached. Please try again later; "
                              "preset questions still work in demo mode.")
    if exc.code in (401, 403) or (exc.code == 400 and "key" in str(exc.message).lower()):
        return MissingKeyError("The Gemini API key was rejected. Check GEMINI_API_KEY in .env.")
    if exc.code == 404:
        return ProviderError("The configured AI model was not found. Check LLM_MODEL in .env.")
    return ProviderError(f"The AI service had a problem (error {exc.code}). Please try again.")

"""The API's language-model client: Groq only (D5), built from the environment on first use."""

from __future__ import annotations

from collections.abc import Mapping

from fastapi import HTTPException

from app.errors import api_error
from litlens_core.llm import (
    GROQ_MODELS,
    GroqProvider,
    LLMClient,
    LLMError,
    ProviderExhaustedError,
)

GROQ_KEY_ENV = "GROQ_API_KEY"

_client: LLMClient | None = None


def build_client(environ: Mapping[str, str]) -> LLMClient | None:
    """A client over Groq's models, or None when the key is not set. Never any other provider."""
    key = environ.get(GROQ_KEY_ENV, "")
    if not key:
        return None
    return LLMClient(GroqProvider(key), GROQ_MODELS)


def get_client(environ: Mapping[str, str]) -> LLMClient:
    """One client per process, so the models' back-off memory and the HTTP connection persist."""
    global _client
    if _client is None:
        built = build_client(environ)
        if built is None:
            raise api_error("not_configured")
        _client = built
    return _client


def refusal_for(error: LLMError) -> HTTPException:
    """The honest answer for a model failure: never the provider's own words."""
    if isinstance(error, ProviderExhaustedError):
        return api_error("provider_exhausted")
    # Anything else (an outage, a rejected request, broken output) is "not answering": the
    # student's next step is the same, and none of the details are theirs to see.
    return api_error("provider_unavailable")

"""The API's language-model client: Groq only (D5), built from the environment on first use."""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.errors import api_error
from litlens_core.llm import (
    GROQ_MODELS,
    Completion,
    Delta,
    Finished,
    GroqProvider,
    LLMClient,
    LLMError,
    ProviderExhaustedError,
    Request,
    Usage,
)
from litlens_core.llm.types import StreamEvent

GROQ_KEY_ENV = "GROQ_API_KEY"
#: Browser tests only (ADR 0021). Set to "1" AND the database must be on this machine, or it is
#: ignored: a deployed site can never answer from the script below, whatever its environment says.
FAKE_ENV = "LITLENS_FAKE_LLM"
SUPABASE_URL_ENV = "NEXT_PUBLIC_SUPABASE_URL"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def fake_allowed(environ: Mapping[str, str]) -> bool:
    """Is the scripted model switched on AND is the database local?"""
    if environ.get(FAKE_ENV, "") != "1":
        return False
    return urlsplit(environ.get(SUPABASE_URL_ENV, "")).hostname in LOCAL_HOSTS


class EchoProvider:
    """A model that answers every question from the first source it is shown, word for word.

    It cites that source twice: once with a sentence copied from it, once with a short verbatim
    quotation. So a browser test sees a real stream, real chips, and real verification, with no
    network and no randomness.
    """

    def _answer(self, request: Request) -> str:
        text = request.messages[-1].content
        found = re.search(r"^\[1\] [^\n]*\n([^\n]+)", text, re.MULTILINE)
        body = found.group(1).strip() if found else ""
        first = re.split(r"(?<=[.!?]) ", body, maxsplit=1)[0].rstrip(".!? ")
        words = re.findall(r"[A-Za-z]+", body)[:4]
        quoted = f' The passage begins "{" ".join(words)}" [1].' if len(words) == 4 else ""
        return f"{first} [1].{quoted}"

    def complete(self, request: Request) -> Completion:
        return Completion(self._answer(request), Usage(10, 5))

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        for word in self._answer(request).split(" "):
            yield Delta(word + " ")
        yield Finished(Usage(10, 5))


_client: LLMClient | None = None


def build_client(environ: Mapping[str, str]) -> LLMClient | None:
    """A client over Groq's models, or None when the key is not set. Never any other provider."""
    if fake_allowed(environ):
        return LLMClient(EchoProvider(), ["echo"])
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
        # Daily limit: nothing helps until tomorrow. Per-minute limit (a rapid run, or several
        # students at once): it clears in seconds, so say "try again in a minute".
        return api_error("provider_exhausted" if error.daily else "provider_busy")
    # Anything else (an outage, a rejected request, broken output) is "not answering": the
    # student's next step is the same, and none of the details are theirs to see.
    return api_error("provider_unavailable")

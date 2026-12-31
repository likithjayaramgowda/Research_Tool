"""The API's language-model client: Groq only (D5), built from the environment on first use."""

from __future__ import annotations

import json
import math
import re
import time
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
from litlens_core.llm.client import MAX_WAIT_S
from litlens_core.llm.types import StreamEvent

GROQ_KEY_ENV = "GROQ_API_KEY"
#: Browser tests only (ADR 0021). Set to "1" AND the database must be on this machine, or it is
#: ignored: a deployed site can never answer from the script below, whatever its environment says.
FAKE_ENV = "LITLENS_FAKE_LLM"
SUPABASE_URL_ENV = "NEXT_PUBLIC_SUPABASE_URL"
#: The longest a question waits inside the request for a busy model before refusing (D36).
BUSY_WAIT_ENV = "LITLENS_BUSY_WAIT_S"
LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def fake_allowed(environ: Mapping[str, str]) -> bool:
    """Is the scripted model switched on AND is the database local?"""
    if environ.get(FAKE_ENV, "") != "1":
        return False
    return urlsplit(environ.get(SUPABASE_URL_ENV, "")).hostname in LOCAL_HOSTS


#: A question containing this word gets the reply in 【n】 brackets.
LENTICULAR_WORD = "lenticular"


class EchoProvider:
    """A model that answers every question from the first source it is shown, word for word.

    It cites that source twice: once with a sentence copied from it, once with a short verbatim
    quotation. So a browser test sees a real stream, real chips, and real verification, with no
    network and no randomness.
    """

    def _answer(self, request: Request) -> str:
        text = request.messages[-1].content
        lenticular = LENTICULAR_WORD in text.rsplit("Question:", 1)[-1]
        found = re.search(r"^\[1\] [^\n]*\n([^\n]+)", text, re.MULTILINE)
        body = found.group(1).strip() if found else ""
        first = re.split(r"(?<=[.!?]) ", body, maxsplit=1)[0].rstrip(".!? ")
        words = body.split()[:4]
        quoted = f' The passage begins "{" ".join(words)}" [1].' if len(words) == 4 else ""
        if lenticular:
            # As gpt-oss sometimes writes: its own brackets, and a "not covered" last line.
            quoted = quoted.replace("[1]", "【1†L1-L4】")
            return f"{first}【1】.{quoted}\nNOT COVERED: the sample size"
        return f"{first} [1].{quoted}"

    def _card(self, request: Request) -> str:
        """A paper card for the structured call: the first passage's first sentence, cited."""
        text = request.messages[-1].content
        found = re.search(r"^\[1\] [^\n]*\n([^\n]+)", text, re.MULTILINE)
        body = found.group(1).strip() if found else ""
        first = re.split(r"(?<=[.!?]) ", body, maxsplit=1)[0].strip()
        said = [{"text": first, "sources": [1]}] if first else None
        card: dict[str, object] = {
            name: None for name in ("question", "method", "data", "findings", "limitations")
        }
        card["question"] = said
        card["findings"] = said
        return json.dumps(card)

    def _support(self, request: Request) -> str:
        """The second reader: every sentence supported, except one that says FLAGME."""
        text = request.messages[-1].content
        verdicts = [
            {
                "id": found.group(1),
                "supported": "FLAGME" not in found.group(2),
                "reason": "The passage does not say this." if "FLAGME" in found.group(2) else "ok",
            }
            for found in re.finditer(r"^Sentence (\w+): (.*)$", text, re.MULTILINE)
        ]
        return json.dumps({"verdicts": verdicts})

    def complete(self, request: Request) -> Completion:
        if request.json_schema is not None and request.schema_name == "CardFields":
            return Completion(self._card(request), Usage(10, 5))
        if request.json_schema is not None and request.schema_name == "SupportReply":
            return Completion(self._support(request), Usage(10, 5))
        return Completion(self._answer(request), Usage(10, 5))

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        answer = self._answer(request)
        if LENTICULAR_WORD in request.messages[-1].content.rsplit("Question:", 1)[-1]:
            # Slowly and in tiny pieces, so markers and the tag arrive cut in half on screen.
            for start in range(0, len(answer), 3):
                time.sleep(0.04)
                yield Delta(answer[start : start + 3])
        else:
            for word in answer.split(" "):
                yield Delta(word + " ")
        yield Finished(Usage(10, 5))


_client: LLMClient | None = None


def busy_wait_s(environ: Mapping[str, str]) -> float:
    """The setting, or the default. A value that is set but unusable raises, like the others."""
    raw = environ.get(BUSY_WAIT_ENV, "")
    if raw == "":
        return MAX_WAIT_S
    seconds = float(raw)
    if not (math.isfinite(seconds) and seconds >= 0):
        raise ValueError(f"{BUSY_WAIT_ENV} must be 0 or more seconds")
    return seconds


def build_client(environ: Mapping[str, str]) -> LLMClient | None:
    """A client over Groq's models, or None when the key is not set. Never any other provider."""
    if fake_allowed(environ):
        return LLMClient(EchoProvider(), ["echo"])
    key = environ.get(GROQ_KEY_ENV, "")
    if not key:
        return None
    return LLMClient(GroqProvider(key), GROQ_MODELS, max_wait_s=busy_wait_s(environ))


#: The one model that double-checks a card. A different model from the writer, so it does not mark
#: its own work; it has its own quota, so it cannot starve the writer. Preview models get
#: withdrawn: when it is gone the check cannot run and cards are saved "Not double-checked".
CHECK_MODEL = "qwen/qwen3.8-27b"
#: The longest the check waits for a busy model. A card is never held up for its warning.
CHECK_WAIT_S = 10.0

_checker: LLMClient | None = None


def build_checker(environ: Mapping[str, str]) -> LLMClient | None:
    """A client over the checking model only, or None when the key is not set."""
    if fake_allowed(environ):
        return LLMClient(EchoProvider(), ["echo"])
    key = environ.get(GROQ_KEY_ENV, "")
    if not key:
        return None
    return LLMClient(GroqProvider(key), [CHECK_MODEL], max_wait_s=CHECK_WAIT_S)


def get_checker(environ: Mapping[str, str]) -> LLMClient:
    """One checking client per process, like the writer's, so its back-off memory persists."""
    global _checker
    if _checker is None:
        built = build_checker(environ)
        if built is None:
            raise api_error("not_configured")
        _checker = built
    return _checker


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

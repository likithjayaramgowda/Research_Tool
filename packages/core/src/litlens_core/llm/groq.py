"""Groq (OpenAI-compatible chat API) as a Provider, over one shared httpx2 client.

Checked against Groq's own pages on 2026-12-06 (console.groq.com/docs/rate-limits, /models,
/structured-outputs). The key is read once and only ever placed in the Authorization header;
errors carry a status and a code, never the response body or the key.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
import re
from collections.abc import Iterator, Mapping
from typing import Any, Literal, cast

import httpx2

from .errors import BUSY_WAIT_S, ProviderRejectedError, ProviderUnavailableError, RateLimitedError
from .types import Completion, Delta, Finished, Limits, Request, StreamEvent, Usage

# Anything that later imports httpx (Langfuse tracing, slice 4.2) must see httpx2's classes.
# This has to happen before such an import, so it is done here, at the first LLM import.
httpx2.alias_httpx()

log = logging.getLogger("litlens.llm")

GROQ_BASE_URL = "https://api.groq.com/openai/v1"
#: Best first: the two production models, then the preview one (previews get withdrawn:
#: qwen3.6-27b was shut down on 2026-09-14). Each has its own 200K tokens a day.
GROQ_MODELS = ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")
#: gpt-oss models think before they answer, and thinking tokens count against the 8K a minute.
#: "low" keeps that small. Qwen's setting is not verified for 3.8, so none is sent.
_EXTRA: Mapping[str, Mapping[str, Any]] = {
    "openai/gpt-oss-120b": {"reasoning_effort": "low"},
    "openai/gpt-oss-20b": {"reasoning_effort": "low"},
}
TIMEOUT = httpx2.Timeout(30.0, connect=5.0)

_shared: httpx2.Client | None = None


def shared_client() -> httpx2.Client:
    """One client per process, so the TLS connection to the provider is reused (open item 15)."""
    global _shared
    if _shared is None or _shared.is_closed:
        _shared = httpx2.Client(timeout=TIMEOUT, limits=httpx2.Limits(max_keepalive_connections=4))
    return _shared


_DURATION = re.compile(r"(?:(\d+(?:\.\d+)?)(ms|h|m|s))")


def parse_duration(text: str | None) -> float | None:
    """Groq's reset times ("2m59.56s", "7.66s", "120ms") in seconds; None if unreadable."""
    if not text:
        return None
    found = _DURATION.findall(text)
    if not found or "".join(n + u for n, u in found) != text:
        return None
    unit = {"h": 3600.0, "m": 60.0, "s": 1.0, "ms": 0.001}
    return sum(float(n) * unit[u] for n, u in found)


def _int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


def read_limits(headers: Mapping[str, str]) -> Limits:
    return Limits(
        remaining_requests=_int(headers.get("x-ratelimit-remaining-requests")),
        remaining_tokens=_int(headers.get("x-ratelimit-remaining-tokens")),
        reset_requests_s=parse_duration(headers.get("x-ratelimit-reset-requests")),
        reset_tokens_s=parse_duration(headers.get("x-ratelimit-reset-tokens")),
    )


#: How long a model sits out when its 429 gave no usable retry-after (seconds).
UNKNOWN_WAIT_S = 60.0


def _retry_after(headers: Mapping[str, str]) -> float | None:
    """Groq's retry-after, in seconds; None if it is missing or not a sensible number."""
    try:
        seconds = float(headers.get("retry-after", ""))
    except ValueError:
        return None
    return seconds if math.isfinite(seconds) and seconds >= 0 else None


def _limit_named(body: bytes) -> Literal["day", "minute"] | None:
    """The kind of limit Groq's message names, e.g. "... on tokens per day (TPD): ..."."""
    message = ""
    with contextlib.suppress(ValueError):
        message = str(_obj(_obj(json.loads(body)).get("error")).get("message") or "")
    if re.search(r"per day|\((?:TPD|RPD)\)", message, re.IGNORECASE):
        return "day"
    if re.search(r"per minute|\((?:TPM|RPM)\)", message, re.IGNORECASE):
        return "minute"
    return None


def rate_limit(headers: Mapping[str, str], body: bytes) -> RateLimitedError:
    """A 429 as "clears soon" or "out for the day" (D36): the header first, the message second.

    When neither can be read it counts as the day's limit. A wrong "busy" invites the student to
    retry all day, and every retry is charged; a wrong "paused" costs them nothing.
    """
    wait = _retry_after(headers)
    if wait is not None:
        return RateLimitedError(wait, daily=wait > BUSY_WAIT_S)
    named = _limit_named(body)
    if named is None:
        log.warning("a 429 had no readable retry-after or limit name: treating it as daily")
    return RateLimitedError(UNKNOWN_WAIT_S, daily=named != "minute")


def _obj(value: object) -> Mapping[str, Any]:
    """`value` as a JSON object, or an empty one: provider JSON is never trusted to be shaped."""
    return cast(Mapping[str, Any], value) if isinstance(value, dict) else {}


def _usage(body: Mapping[str, Any]) -> Usage:
    usage = _obj(body.get("usage")) or _obj(_obj(body.get("x_groq")).get("usage"))
    return Usage(int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0))


class GroqProvider:
    def __init__(
        self,
        api_key: str,
        http: httpx2.Client | None = None,
        base_url: str = GROQ_BASE_URL,
    ) -> None:
        if not api_key:
            raise ValueError("no API key")
        self._key = api_key
        self._http = http
        self._url = f"{base_url}/chat/completions"

    @property
    def http(self) -> httpx2.Client:
        return self._http or shared_client()

    def _payload(self, request: Request, stream: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": request.model,
            "messages": [{"role": m.role, "content": m.content} for m in request.messages],
            "temperature": request.temperature,
            **_EXTRA.get(request.model, {}),
        }
        if request.max_tokens is not None:
            body["max_completion_tokens"] = request.max_tokens
        if request.json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": request.schema_name,
                    "strict": True,
                    "schema": request.json_schema,
                },
            }
        if stream:
            body["stream"] = True
        return body

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    @staticmethod
    def _raise_for(status: int, headers: Mapping[str, str], body: bytes) -> None:
        if status == 429:
            raise rate_limit(headers, body)
        if status >= 500 or status in (408, 409):
            raise ProviderUnavailableError(f"status {status}")
        if status >= 400:
            code = ""
            with contextlib.suppress(ValueError):
                code = str(_obj(_obj(json.loads(body)).get("error")).get("code") or "")
            raise ProviderRejectedError(status, code)

    def complete(self, request: Request) -> Completion:
        try:
            response = self.http.post(
                self._url, headers=self._headers(), json=self._payload(request, False)
            )
        except httpx2.HTTPError as error:
            raise ProviderUnavailableError(type(error).__name__) from error
        self._raise_for(response.status_code, response.headers, response.content)
        body = _obj(response.json())
        choices = cast(list[object], body.get("choices") or [])
        text = str(_obj(_obj(choices[0]).get("message")).get("content") or "") if choices else ""
        return Completion(text, _usage(body), read_limits(response.headers))

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        usage = Usage()
        try:
            with self.http.stream(
                "POST", self._url, headers=self._headers(), json=self._payload(request, True)
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    self._raise_for(response.status_code, response.headers, response.content)
                limits = read_limits(response.headers)
                for line in response.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = _obj(json.loads(data))
                    except ValueError:
                        continue
                    if chunk.get("usage") or chunk.get("x_groq"):
                        found = _usage(chunk)
                        if found.input_tokens or found.output_tokens:
                            usage = found
                    for choice in cast(list[object], chunk.get("choices") or []):
                        text = _obj(_obj(choice).get("delta")).get("content")
                        if text:
                            yield Delta(str(text))
        except httpx2.HTTPError as error:
            raise ProviderUnavailableError(type(error).__name__) from error
        yield Finished(usage, limits)

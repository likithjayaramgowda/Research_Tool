"""Plain data shared by the client and the providers."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass(frozen=True)
class Usage:
    """Tokens the provider says a call used. Recorded per user per day (open item 5)."""

    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )


@dataclass(frozen=True)
class Limits:
    """What the provider's rate-limit headers said after a call (None: not reported)."""

    remaining_requests: int | None = None
    remaining_tokens: int | None = None
    reset_requests_s: float | None = None
    reset_tokens_s: float | None = None


@dataclass(frozen=True)
class Request:
    model: str
    messages: tuple[Message, ...]
    #: A JSON schema for the answer (strict structured output), or None for free text.
    json_schema: Mapping[str, Any] | None = None
    schema_name: str = "answer"
    max_tokens: int | None = None
    temperature: float = 0.0


@dataclass(frozen=True)
class Completion:
    text: str
    usage: Usage
    limits: Limits = Limits()


@dataclass(frozen=True)
class Delta:
    text: str


@dataclass(frozen=True)
class Finished:
    usage: Usage
    limits: Limits = Limits()


StreamEvent = Delta | Finished


class Provider(Protocol):
    """One language-model service. Raises the errors in `errors`, never a raw HTTP error."""

    def complete(self, request: Request) -> Completion: ...

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        """Text deltas, then exactly one Finished. Errors before the first delta may be retried
        on another model; the client cannot take back text it has already shown."""
        ...


@dataclass(frozen=True)
class LLMResult[T]:
    """What a call returns: the output and exactly which model and prompt made it (R15)."""

    output: T
    model: str
    prompt_version: str
    usage: Usage

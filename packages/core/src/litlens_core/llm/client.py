"""The model client: a fallback chain over one provider, with streaming and typed answers.

It knows nothing about Groq. A provider (types.Provider) turns one Request into one answer or one
of the errors in `errors`; this module decides what to do about them:

* A model that hits a limit is put aside for as long as the provider said (retry-after, or the
  reset time in the rate-limit headers) and the next model in the chain is tried. A model that
  is nearly out (the headers say so after a good call) is put aside before it can refuse.
* When every model is aside and one is only busy (a per-minute limit) for a short while, the
  client waits and tries again, once, so the student just gets a slower answer. A long wait is not
  worth it, because the student is watching a spinner. Then ProviderExhaustedError says so, and the
  API turns that into an honest refusal.
* One request is never sent in a tight loop: each pass over the chain either succeeds, sleeps,
  or ends.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from .errors import (
    BUSY_WAIT_S,
    AllUnavailableError,
    InvalidOutputError,
    LLMError,
    ProviderExhaustedError,
    ProviderRejectedError,
    ProviderUnavailableError,
    RateLimitedError,
)
from .prompts import Prompt
from .types import (
    Completion,
    Delta,
    Finished,
    Limits,
    LLMResult,
    Message,
    Provider,
    Request,
    Usage,
)

#: The longest the client will sleep to let a per-minute limit clear (seconds). Longer than this
#: and the student gets the honest refusal instead of a spinner. A setting in the API (D36).
MAX_WAIT_S = 20.0
#: How long a model that failed for a reason other than quota sits out (seconds).
UNAVAILABLE_PAUSE_S = 5.0
#: A model with fewer tokens left in its minute than this is put aside until the minute resets.
LOW_TOKENS = 600
#: Longest a "nearly out" model is put aside on the strength of headers alone.
MAX_HEADER_PAUSE_S = 60.0
#: Provider codes that mean "the model's answer broke the schema" (retried like invalid output).
SCHEMA_FAILURE_CODES = frozenset({"json_validate_failed"})


@dataclass
class LLMClient:
    provider: Provider
    #: Best first. Each model has its own quota, so a later one is a real second chance.
    models: Sequence[str]
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    max_wait_s: float = MAX_WAIT_S
    _aside_until: dict[str, float] = field(default_factory=dict[str, float], init=False)
    #: Why a model is aside: "quota" or "down". Decides which refusal is honest.
    _aside_why: dict[str, str] = field(default_factory=dict[str, str], init=False)
    #: Whether a model is aside for a per-day limit (as opposed to a per-minute one).
    _aside_daily: dict[str, bool] = field(default_factory=dict[str, bool], init=False)

    def __post_init__(self) -> None:
        if not self.models:
            raise ValueError("the model chain is empty")

    # ── the chain ───────────────────────────────────────────────────────────────────────────
    def _ready(self) -> list[str]:
        now = self.clock()
        return [m for m in self.models if self._aside_until.get(m, 0.0) <= now]

    def _put_aside(
        self, model: str, seconds: float, why: str = "quota", daily: bool = False
    ) -> None:
        until = self.clock() + max(seconds, 0.0)
        if until >= self._aside_until.get(model, 0.0):
            self._aside_until[model] = until
            self._aside_why[model] = why
            self._aside_daily[model] = daily

    def _note_limits(self, model: str, limits: Limits) -> None:
        """Put a model aside before it refuses, when its own headers say it is nearly out."""
        if limits.remaining_requests == 0 and limits.reset_requests_s is not None:
            # Groq's request headers count per DAY, so a far-off reset means out for the day.
            self._put_aside(
                model,
                min(limits.reset_requests_s, MAX_HEADER_PAUSE_S),
                daily=limits.reset_requests_s > BUSY_WAIT_S,
            )
        elif (
            limits.remaining_tokens is not None
            and limits.remaining_tokens < LOW_TOKENS
            and limits.reset_tokens_s is not None
        ):
            self._put_aside(model, min(limits.reset_tokens_s, MAX_HEADER_PAUSE_S))

    def _through_chain[T](self, attempt: Callable[[str], T]) -> tuple[str, T]:
        """Run `attempt(model)` on the first model that works, sitting out those that cannot."""
        waited = False
        # Passes allowed for a pause that ended while other models were being asked. Bounded, so
        # a model that keeps saying "retry after 0 s" cannot keep us here.
        free_passes = len(self.models)
        while True:
            for model in self._ready():
                try:
                    return model, attempt(model)
                except RateLimitedError as error:
                    self._put_aside(model, error.retry_after, daily=error.daily)
                except ProviderUnavailableError:
                    self._put_aside(model, UNAVAILABLE_PAUSE_S, "down")
            now = self.clock()
            soonest = min(self._aside_until.get(m, 0.0) for m in self.models) - now
            # Only a busy model is worth waiting for: not an outage, not a day's limit.
            busy = [
                self._aside_until[m] - now
                for m in self.models
                if self._aside_why.get(m) == "quota" and not self._aside_daily[m]
            ]
            if busy and min(busy) <= 0 and free_passes:
                # Ready already: ask it again without spending the one wait.
                free_passes -= 1
                continue
            if busy and min(busy) <= self.max_wait_s and not waited:
                waited = True
                self.sleep(max(min(busy), 0.0))
                continue
            if all(self._aside_why.get(m) == "down" for m in self.models):
                raise AllUnavailableError("no model in the chain answered")
            raise ProviderExhaustedError(
                retry_after=max(soonest, 0.0),
                daily=all(self._aside_daily.get(m, False) for m in self.models),
            )

    # ── free text ───────────────────────────────────────────────────────────────────────────
    def complete(self, prompt: Prompt, **variables: str) -> LLMResult[str]:
        messages = prompt.render(**variables)
        completion, model = self._complete(messages, None, "")
        return LLMResult(completion.text, model, prompt.stamp, completion.usage)

    def _complete(
        self,
        messages: tuple[Message, ...],
        schema: dict[str, Any] | None,
        name: str,
        max_tokens: int | None = None,
    ) -> tuple[Completion, str]:
        def attempt(model: str) -> Completion:
            done = self.provider.complete(
                Request(
                    model,
                    messages,
                    json_schema=schema,
                    schema_name=name or "answer",
                    max_tokens=max_tokens,
                )
            )
            self._note_limits(model, done.limits)
            return done

        model, done = self._through_chain(attempt)
        return done, model

    # ── typed answers ───────────────────────────────────────────────────────────────────────
    def structured[M: BaseModel](
        self, prompt: Prompt, schema: type[M], *, max_tokens: int | None = None, **variables: str
    ) -> LLMResult[M]:
        """An answer checked against a Pydantic model; one retry, then InvalidOutputError.

        The schema goes to the provider for constrained output, and the answer is validated again
        here, because "the provider promised" is not a check.
        """
        json_schema = schema.model_json_schema()
        messages = prompt.render(**variables)
        used = Usage()
        problem = ""
        for attempt_number in range(2):
            try:
                completion, model = self._complete(
                    messages, json_schema, schema.__name__, max_tokens
                )
            except ProviderRejectedError as error:
                if error.code not in SCHEMA_FAILURE_CODES:
                    raise
                problem = "the provider could not produce JSON matching the schema"
            else:
                used += completion.usage
                try:
                    parsed = schema.model_validate_json(completion.text)
                except (ValidationError, ValueError) as error:
                    problem = _short(error)
                else:
                    return LLMResult(parsed, model, prompt.stamp, used)
                messages = (
                    *prompt.render(**variables),
                    Message("assistant", completion.text),
                    Message(
                        "user",
                        "That did not match the schema (" + problem + "). "
                        "Reply again with only the JSON object.",
                    ),
                )
            if attempt_number == 1:
                break
        raise InvalidOutputError(problem)

    # ── streaming ───────────────────────────────────────────────────────────────────────────
    def stream(
        self, prompt: Prompt, *, max_tokens: int | None = None, **variables: str
    ) -> TextStream:
        """`max_tokens` caps what the model may write, thinking included (the answer's budget)."""
        return TextStream(self, prompt, prompt.render(**variables), max_tokens=max_tokens)


@dataclass
class TextStream:
    """Text as it arrives. Iterate it; afterwards `result` says which model and prompt made it.

    A model that fails before its first word (a limit, an outage) is replaced by the next one
    without the reader noticing. After the first word it cannot be: the error ends the stream.
    """

    client: LLMClient
    prompt: Prompt
    messages: tuple[Message, ...]
    max_tokens: int | None = None
    result: LLMResult[str] | None = None
    first_token_s: float | None = None

    def __iter__(self) -> Iterator[str]:
        started = self.client.clock()
        pieces: list[str] = []
        chosen = ""
        finished: Finished | None = None

        def attempt(model: str) -> tuple[Iterator[Any], Delta | Finished]:
            events = iter(
                self.client.provider.stream(
                    Request(model, self.messages, max_tokens=self.max_tokens)
                )
            )
            # Pull the first event inside the try: a limit usually shows up right here.
            return events, next(events, Finished(Usage()))

        chosen, (events, first) = self.client._through_chain(attempt)  # pyright: ignore[reportPrivateUsage]
        event: Delta | Finished = first
        while True:
            if isinstance(event, Delta):
                if self.first_token_s is None:
                    self.first_token_s = self.client.clock() - started
                pieces.append(event.text)
                yield event.text
            else:
                finished = event
                break
            try:
                event = next(events)
            except StopIteration:
                finished = Finished(Usage())
                break
            except (RateLimitedError, ProviderUnavailableError) as error:
                raise LLMError("the stream broke after it had started") from error
        self.client._note_limits(chosen, finished.limits)  # pyright: ignore[reportPrivateUsage]
        self.result = LLMResult("".join(pieces), chosen, self.prompt.stamp, finished.usage)


def _short(error: Exception) -> str:
    text = " ".join(str(error).split())
    return text[:300]

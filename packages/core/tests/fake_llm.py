"""A scripted provider and a clock that only moves when the client sleeps."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field

from litlens_core.llm import (
    Completion,
    Delta,
    Finished,
    Limits,
    Request,
    Usage,
)
from litlens_core.llm.types import StreamEvent

#: What a scripted model does on its next call: text, or an exception to raise.
Step = str | Exception


@dataclass
class FakeProvider:
    #: Per model, the steps it will take in order; the last one repeats.
    script: dict[str, list[Step]]
    usage: Usage = Usage(10, 5)
    limits: Limits = Limits()
    #: Every request received, in order.
    seen: list[Request] = field(default_factory=list[Request])

    def _step(self, request: Request) -> Step:
        self.seen.append(request)
        steps = self.script[request.model]
        return steps.pop(0) if len(steps) > 1 else steps[0]

    def complete(self, request: Request) -> Completion:
        step = self._step(request)
        if isinstance(step, Exception):
            raise step
        return Completion(step, self.usage, self.limits)

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        step = self._step(request)
        if isinstance(step, Exception):
            raise step
        for word in step.split(" "):
            yield Delta(word + " ")
        yield Finished(self.usage, self.limits)


@dataclass
class FakeClock:
    now: float = 1000.0
    slept: list[float] = field(default_factory=list[float])

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds

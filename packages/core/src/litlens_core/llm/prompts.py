"""Versioned prompts (R15).

Every prompt the app sends lives here with an id and a version. A result records which prompt
version made it, so changing a prompt means a new version and the old rows can be found and
re-run. Never edit the text of a published version: add version "2" instead.
"""

from __future__ import annotations

from dataclasses import dataclass

from .types import Message


@dataclass(frozen=True)
class Prompt:
    id: str
    version: str
    system: str
    #: The user message, with {placeholders} filled in by `render`.
    user: str

    @property
    def stamp(self) -> str:
        """What is stored beside a generated row: "ping@1"."""
        return f"{self.id}@{self.version}"

    def render(self, **variables: str) -> tuple[Message, ...]:
        # str.format_map on a plain template: a missing variable raises KeyError, loudly.
        return (
            Message("system", self.system),
            Message("user", self.user.format_map(variables)),
        )


_REGISTRY: dict[str, Prompt] = {}


def register(prompt: Prompt) -> Prompt:
    if prompt.stamp in _REGISTRY:
        raise ValueError(f"prompt {prompt.stamp} is already registered")
    _REGISTRY[prompt.stamp] = prompt
    return prompt


def get(stamp: str) -> Prompt:
    return _REGISTRY[stamp]


def all_prompts() -> list[Prompt]:
    return list(_REGISTRY.values())


#: A tiny prompt for the opt-in smoke test and for checking the wiring. Not user-facing.
PING = register(
    Prompt(
        id="ping",
        version="1",
        system="You are a test endpoint. Reply with exactly one word and nothing else.",
        user="Reply with the word: {word}",
    )
)

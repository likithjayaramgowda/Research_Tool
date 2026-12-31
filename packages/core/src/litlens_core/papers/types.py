"""The common result of every source (D44). A missing value stays empty (D20), never guessed."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal, Protocol

SourceName = Literal["openalex", "arxiv", "semanticscholar"]

#: What a source's own id looks like, so a result id sent by a browser can be checked before it
#: is used for anything (it names a record at the source; it is never a link).
_ID_SHAPES: dict[str, re.Pattern[str]] = {
    "openalex": re.compile(r"W\d{1,12}"),
    "arxiv": re.compile(r"(?:\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})"),
    "semanticscholar": re.compile(r"[0-9a-f]{40}"),
}


def result_id(source: str, source_id: str) -> str:
    """ "openalex:W123": the id a browser sends back to say which result it means."""
    return f"{source}:{source_id}"


def parse_result_id(value: str) -> tuple[SourceName, str] | None:
    """The source and the source's own id, or None for anything that is not exactly that shape."""
    source, _, sid = value.partition(":")
    pattern = _ID_SHAPES.get(source)
    if pattern is None or not pattern.fullmatch(sid):
        return None
    return source, sid  # type: ignore[return-value]


@dataclass(frozen=True)
class Route:
    """One way to reach a paper: which source knows it, and the licence that source states for
    the copy it would give us (None: it does not say)."""

    source: SourceName
    source_id: str
    licence: str | None = None
    #: Where the copy this licence belongs to is hosted ("aclanthology.org"); None when the source
    #: did not say or the address told us nothing (a DOI resolver). Only OpenAlex gives one: its
    #: licence is the licence of its best open copy, and this says where that copy lives.
    copy_host: str | None = None


@dataclass(frozen=True)
class PaperResult:
    """One search result. `routes` lists every source that returned it, after merging."""

    title: str | None = None
    authors: tuple[str, ...] = ()
    year: int | None = None
    abstract: str | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    #: The page about the paper at its source (a canonical address built from ids, never taken
    #: from a response).
    source_link: str | None = None
    #: Whether the source says it holds a PDF copy we could fetch.
    has_pdf: bool = False
    routes: tuple[Route, ...] = ()
    #: Set when the paper is already in the student's topic.
    in_topic: bool = False
    extra: dict[str, str] = field(default_factory=dict[str, str])

    @property
    def first(self) -> Route | None:
        return self.routes[0] if self.routes else None


class PaperSource(Protocol):
    """What a source must offer. CORE and PubMed Central can be added later by implementing this
    and nothing else changes for callers."""

    name: SourceName

    def search(self, query: str, limit: int) -> list[PaperResult]: ...

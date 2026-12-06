"""What a parser says about a PDF, whichever parser it was (R15).

Both parsers in the worker (Docling, and the pypdfium2 fallback) produce a `ParsedDocument`, and
everything after parsing (chunking now, highlighting in slice 2.4) reads only these types.

Coordinates: a `Box` is in fractions of its page (0 to 1), with the origin at the TOP LEFT, so a
viewer can place it at any zoom by multiplying by the rendered page's width and height.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol

BlockKind = Literal["body", "heading", "table", "caption", "header_footer"]


# Control characters (Postgres refuses NUL outright) and unpaired surrogates, both of which
# broken PDF fonts can produce.
_UNSTORABLE = re.compile("[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff\ufffe\uffff]")


def clean(text: str) -> str:
    """Text as it can be stored: no control characters, runs of blank space made one space."""
    return " ".join(_UNSTORABLE.sub(" ", text).split())


@dataclass(frozen=True)
class Box:
    """A rectangle on one page (pages count from 1)."""

    page: int
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass(frozen=True)
class Block:
    """One piece of the document, in reading order."""

    kind: BlockKind
    text: str
    #: Where it is. More than one box when a paragraph runs onto the next column or page.
    boxes: tuple[Box, ...]
    #: The heading it sits under; None before the first heading (title, authors).
    section: str | None


@dataclass(frozen=True)
class Author:
    family: str
    given: str
    #: The name exactly as the source printed it, kept when `family` and `given` are a guess
    #: (arXiv lists "Given Family" as one string), so a later pass can split it better.
    full: str | None = None


@dataclass(frozen=True)
class Metadata:
    """Reference metadata (D20). Only what was found; everything else stays None."""

    title: str | None = None
    authors: tuple[Author, ...] = ()
    year: int | None = None
    journal: str | None = None
    doi: str | None = None


@dataclass(frozen=True)
class ParsedDocument:
    blocks: tuple[Block, ...]
    page_count: int
    metadata: Metadata
    #: Which parser produced this, with its version, e.g. "docling 2.156.0".
    parser: str


#: Called with the fraction of the document parsed so far, 0 to 1.
Progress = Callable[[float], None]


class Parser(Protocol):
    def parse(self, data: bytes, page_count: int, on_progress: Progress) -> ParsedDocument: ...

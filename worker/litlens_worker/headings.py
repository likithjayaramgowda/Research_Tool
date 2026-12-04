"""Rules about a paper's headings and metadata that both parsers share.

D20: reference metadata is copied from the paper or left empty. Nothing here guesses a value.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from litlens_core.document import Block, Metadata

_NUMBERED = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[IVX]+\.)\s+\S")
# Headings that papers leave unnumbered even when the rest are numbered.
_UNNUMBERED = re.compile(
    r"^(?:abstract|keywords?|index terms|ccs concepts|highlights|summary|introduction|"
    r"references|bibliography|acknowledge?ments?|contents)\b",
    re.IGNORECASE,
)
_BODY_STARTS = re.compile(r"^(?:abstract\b|(?:1\.?|I\.)\s+introduction\b|introduction\b)", re.I)
_DOI = re.compile(
    r"(?:\bdoi\s*[:=]?\s*|https?://(?:dx\.)?doi\.org/)(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE
)


def is_numbered(heading: str) -> bool:
    return _NUMBERED.match(heading) is not None


def find_title(headings_on_page_one: Sequence[str]) -> str | None:
    """The paper's title, if page one shows it unmistakably.

    Docling labels no titles on the arXiv papers tried (2026-12-04): the title arrives as the
    first section header. It is accepted only if it comes before the abstract or introduction,
    is not itself one of the usual headings, and has at least three words.
    """
    if not headings_on_page_one:
        return None
    first = headings_on_page_one[0].strip()
    if is_numbered(first) or _UNNUMBERED.match(first) or not 3 <= len(first.split()) <= 40:
        return None
    if not any(_BODY_STARTS.match(h.strip()) for h in headings_on_page_one[1:]):
        return None
    return first


def false_headings(blocks: Sequence[Block], title: str | None) -> set[int]:
    """Indexes of page-one "headings" that are really author names or affiliations.

    Seen on arXiv 2311.09476: names in a two-column author block come out as section headers,
    scattered between the real ones, and would put the introduction under "Matei Zaharia". In a
    paper that numbers its headings, an unnumbered heading on page one that is neither the title
    nor one of the usual unnumbered ones is not a section.
    """
    headings = [(i, b) for i, b in enumerate(blocks) if b.kind == "heading"]
    if sum(is_numbered(b.text) for _, b in headings) < 2:
        return set()
    return {
        i
        for i, b in headings
        if b.boxes
        and b.boxes[0].page == 1
        and b.text != title
        and not is_numbered(b.text)
        and not _UNNUMBERED.match(b.text)
    }


def assign_sections(blocks: Sequence[Block]) -> tuple[tuple[Block, ...], str | None]:
    """Give every block the heading it sits under. Returns the blocks and the title found.

    The title is a heading but not a section, so the authors under it have no section.
    """
    on_first = [b.text for b in blocks if b.kind == "heading" and b.boxes and b.boxes[0].page == 1]
    title = find_title(on_first)
    false = false_headings(blocks, title)
    section: str | None = None
    out: list[Block] = []
    for i, block in enumerate(blocks):
        kind = "body" if i in false else block.kind
        if kind == "heading":
            section = None if block.text == title else block.text
        under = None if kind == "header_footer" else section
        out.append(Block(kind, block.text, block.boxes, under))
    return tuple(out), title


def find_doi(blocks: Sequence[Block]) -> str | None:
    """A DOI the paper prints for itself: on page one, marked as a DOI, and only one of them."""
    found: set[str] = set()
    for block in blocks:
        if not block.boxes or block.boxes[0].page != 1:
            continue
        for match in _DOI.finditer(block.text):
            found.add(match.group(1).rstrip(".,;:)]}"))
    return found.pop() if len(found) == 1 else None


def metadata_from(blocks: Sequence[Block], title: str | None) -> Metadata:
    """Title and DOI as printed. Authors, year and venue stay empty: neither parser reports them,
    and working them out from loose text would be guessing (D20)."""
    return Metadata(title=title, doi=find_doi(blocks))

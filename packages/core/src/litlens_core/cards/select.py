"""Which passages a paper card is written from (slice 3.1, D43): pure rules, no database.

Three choices are made here, from text and headings only:

* the **lead passage**: the paper's abstract, else its first passage that reads as prose (so an
  author list or a list of affiliations is never the lead);
* which passages are in an **appendix**, by heading, never by where they sit in the file (some
  journals print the Methods after the References);
* a field's best passages, **outside appendices** where there are any.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

#: Common English words. Prose is full of them; an author list or a table has almost none.
_STOP_TEXT = (
    "the of and is are was were we that to in for a an with by as on this these it its be from "
    "which at or our can has have not than their there been also"
)
_STOPWORDS = frozenset(_STOP_TEXT.split())
_WORD = re.compile(r"[A-Za-z']+")
_SENTENCE_END = re.compile(r"[a-z)]{2}[.!?](?:\s|$)")

#: A passage reads as prose from this many words, and at least this share of them common ones.
MIN_PROSE_WORDS = 40
MIN_STOPWORD_SHARE = 0.15
MIN_SENTENCES = 2
MAX_DIGIT_SHARE = 0.10


def reads_as_prose(text: str) -> bool:
    """Does this passage read as running sentences, not an author list, a table or a caption?"""
    words = _WORD.findall(text)
    if len(words) < MIN_PROSE_WORDS:
        return False
    stop = sum(w.lower() in _STOPWORDS for w in words) / len(words)
    digits = sum(ch.isdigit() for ch in text) / len(text)
    return (
        stop >= MIN_STOPWORD_SHARE
        and digits <= MAX_DIGIT_SHARE
        and len(_SENTENCE_END.findall(text)) >= MIN_SENTENCES
    )


@dataclass(frozen=True)
class LeadCandidate:
    """The start of a paper, as stored: enough to choose its lead passage."""

    chunk_id: str
    ordinal: int
    section: str | None
    text: str
    is_reference: bool = False


def lead_chunk_id(chunks: Iterable[LeadCandidate]) -> str | None:
    """The abstract's passage if a section is named Abstract; otherwise the first passage that
    reads as prose. A passage under the paper's own title counts: some papers print all their
    text under it."""
    ordered = sorted((c for c in chunks if not c.is_reference), key=lambda c: c.ordinal)
    for chunk in ordered:
        name = (chunk.section or "").strip().rstrip(".:").casefold()
        if name == "abstract" and reads_as_prose(chunk.text):
            return chunk.chunk_id
    for chunk in ordered:
        if reads_as_prose(chunk.text):
            return chunk.chunk_id
    return None


# ── appendices ───────────────────────────────────────────────────────────────────────────────
_APPENDIX_WORD = re.compile(
    r"^(?:(?:web|online)\s+)?(?:appendix|appendices)\b"
    r"|^(?:supplementary|supplemental|supporting\s+information|extended\s+data)\b"
    r"|^table\s+s\d",
    re.IGNORECASE,
)
#: "A.1 Prompts", "B. DATA REDUCTION", "S2.1 Summary", "D Offline Indexing": a letter that
#: numbers an appendix section, then its title.
_APPENDIX_LETTER = re.compile(r"^(?:[A-Z]\.\d|S\d+(?:\.\d+)?\b|[A-Z][.:]?\s+[A-Z])")
#: A numbered main heading ("5 Results", "4.1. Method"): it ends an appendix's run.
_NUMBERED = re.compile(r"^\d+(?:\.\d+)*\.?\s+\S")


def is_appendix_heading(section: str | None, title: str | None = None) -> bool:
    """Does this heading open an appendix or supplement? A heading equal to the paper's own title
    never does ("A New Equilibrium" is not appendix A)."""
    heading = (section or "").strip()
    if not heading or (title and heading.casefold() == title.strip().casefold()):
        return False
    return bool(_APPENDIX_WORD.match(heading) or _APPENDIX_LETTER.match(heading))


def appendix_chunk_ids(
    outline: Sequence[tuple[str, int, str | None]], title: str | None = None
) -> set[str]:
    """The passages inside an appendix, from (chunk id, ordinal, heading) rows of one paper.

    An appendix starts at a heading that says so and runs through the passages after it, whose
    own headings can be anything ("Instructions", "Demonstrations"), until a numbered main
    heading. Where it sits in the file does not matter: a "Methods" printed after the References
    is not in an appendix unless an appendix heading came before it.
    """
    inside: set[str] = set()
    in_appendix = False
    for chunk_id, _ordinal, heading in sorted(outline, key=lambda row: row[1]):
        if is_appendix_heading(heading, title):
            in_appendix = True
        elif in_appendix and heading and _NUMBERED.match(heading.strip()):
            in_appendix = False
        if in_appendix:
            inside.add(chunk_id)
    return inside


def outside_appendices(ranked: Sequence[str], appendix: set[str], limit: int) -> list[str]:
    """The best `limit` of these passages (best first), leaving out appendix passages. If nothing
    is outside an appendix, the appendix passages are used: a thin source beats none."""
    outside = [c for c in ranked if c not in appendix]
    return (outside or list(ranked))[:limit]


# ── sections that state limitations ──────────────────────────────────────────────────────────
_LIMITATION_HEADING = re.compile(
    r"\b(?:limitations?|threats?\s+to\s+validity|caveats|future\s+(?:work|research|directions))\b",
    re.IGNORECASE,
)
#: At most this many passages are added for the limitations field by heading.
MAX_LIMITATION_PASSAGES = 2


def is_limitation_heading(section: str | None) -> bool:
    """Does this heading name a place where authors state limitations or leave work for later?"""
    return bool(section and _LIMITATION_HEADING.search(section))


def limitation_chunk_ids(outline: Sequence[tuple[str, int, str | None]]) -> list[str]:
    """The first passages, in reading order, under a heading that names limitations. A search by
    meaning does not reliably find a section that is only called "Limitations": its passage says
    what the limits are, not that they are limits."""
    named = sorted(
        (row for row in outline if is_limitation_heading(row[2])), key=lambda row: row[1]
    )
    return [chunk_id for chunk_id, _ordinal, _heading in named[:MAX_LIMITATION_PASSAGES]]

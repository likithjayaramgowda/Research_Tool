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
#: "S2.1 Summary statistics": a supplement's own numbering.
_SUPPLEMENT_NUMBER = re.compile(r"^S\d+(?:\.\d+)*\b")
#: A heading that begins with one capital letter: "A.1 Prompts", "B. DATA REDUCTION", "D Offline".
_LETTER = re.compile(r"^([A-Z])(?:\.(\d+))?[.:]?\s+\S")
#: "I. INTRODUCTION", "V. RESULTS": a Roman numeral with its full stop, a main heading.
_ROMAN_DOT = re.compile(r"^(?:I{1,3}|IV|VI{0,3}|IX|X{1,3})\.\s+\S")
#: "II Method", "III Results" without the full stop (a lone "I", "V" or "X" is not matched: it may
#: just as well be an appendix letter).
_ROMAN_PLAIN = re.compile(r"^(?:I{2,3}|IV|VI{1,3}|IX|X{2,3})[.:]?\s+\S")
_REFERENCES_HEADING = re.compile(
    r"^(?:\d+[.)]?\s*)?(?:references?|bibliography|works\s+cited|literature\s+cited)\b",
    re.IGNORECASE,
)
#: A numbered main heading ("5 Results", "4.1. Method"): it ends an appendix's run.
_NUMBERED = re.compile(r"^\d+(?:\.\d+)*\.?\s+\S")


def is_appendix_heading(section: str | None, title: str | None = None) -> bool:
    """Does this heading say, by itself, that an appendix or supplement starts? A heading equal to
    the paper's own title never does. A single letter ("A Details", "I. Introduction") says nothing
    by itself: whether it numbers an appendix depends on where it is (see `appendix_chunk_ids`)."""
    heading = _clean_heading(section, title)
    return bool(heading and (_APPENDIX_WORD.match(heading) or _SUPPLEMENT_NUMBER.match(heading)))


def _clean_heading(section: str | None, title: str | None) -> str:
    heading = (section or "").strip()
    return "" if title and heading.casefold() == title.strip().casefold() else heading


def _lettered_run_from(
    rows: Sequence[tuple[str, int, str | None]], title: str | None
) -> int | None:
    """Where an appendix numbered A, B, C … starts, when it is not marked any other way.

    The letters must run in order: an "A" (or "A.1") after at least one other heading, then a "B"
    or an "A.2", with no second "A", and no numbered or Roman main heading after the first "A"
    (the subsections "A. Data", "B. Model" of a paper with Roman main headings fail that).
    """
    letters: list[tuple[int, str, int | None]] = []
    firsts: int | None = None
    previous = ""
    for position, (_id, ordinal, section) in enumerate(rows):
        heading = _clean_heading(section, title)
        new_heading, previous = heading != previous, heading  # many passages share one heading
        found = _LETTER.match(heading) if heading and new_heading else None
        if found and not (_ROMAN_DOT.match(heading) and found.group(1) in "IVX"):
            number = int(found.group(2)) if found.group(2) else None
            letters.append((ordinal, found.group(1), number))
            if firsts is None and found.group(1) == "A" and number in (None, 1):
                firsts = position
    if firsts is None or not any(_clean_heading(r[2], title) for r in rows[:firsts]):
        return None
    start = rows[firsts][1]
    after = [row for row in letters if row[0] >= start]
    continues = any(
        letter == "B" or (letter == "A" and number is not None and number >= 2)
        for _o, letter, number in after
    )
    plain_as = sum(1 for _o, letter, number in after if letter == "A" and number is None)
    main_after = any(
        _NUMBERED.match(h) or _ROMAN_DOT.match(h) or _ROMAN_PLAIN.match(h)
        for _i, o, section in rows
        if o > start and (h := _clean_heading(section, title))
    )
    return start if continues and plain_as <= 1 and not main_after else None


def appendix_chunk_ids(
    outline: Sequence[tuple[str, int, str | None]], title: str | None = None
) -> set[str]:
    """The passages inside an appendix, from (chunk id, ordinal, heading) rows of one paper.

    An appendix starts at a heading that says so ("Appendix", "Supplementary", "S2.1"), or at a
    single-letter heading ("A.1 Prompts", "D Offline Indexing") that comes after a References or
    an appendix heading, or that starts a run of letters in order (see `_lettered_run_from`). Its
    passages run on through headings of any kind ("Instructions", "Demonstrations") until a
    numbered or Roman main heading ("5 Results", "V. RESULTS"). Roman numerals before the
    References are main headings, never appendix letters. Where a passage sits in the file does not
    matter: a "Methods" printed after the References is not in an appendix unless an appendix
    heading came before it.
    """
    rows = sorted(outline, key=lambda row: row[1])
    run_from = _lettered_run_from(rows, title)
    inside: set[str] = set()
    in_appendix = seen_references = seen_word = False
    for chunk_id, ordinal, section in rows:
        heading = _clean_heading(section, title)
        starts = False
        if heading:
            if _REFERENCES_HEADING.match(heading):
                seen_references = True
            if _APPENDIX_WORD.match(heading):
                seen_word = True
            late = seen_references or seen_word or in_appendix
            if is_appendix_heading(heading):
                starts = True
            elif _LETTER.match(heading) and not _ROMAN_DOT.match(heading):
                starts = late or (run_from is not None and ordinal >= run_from)
            if starts:
                in_appendix = True
            elif in_appendix and (_NUMBERED.match(heading) or _ROMAN_DOT.match(heading)):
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

"""Chunker v1. Owner: Likith Jayaram Gowda (D16). Design worked out question by question,
2026-12-15 to 2026-12-22; code drafted with Claude (D15).

v0 got the SIZES right: whole sentences, one section per chunk, 300 to 400 tokens, 50 shared.
v1 keeps them exactly and changes two other things:

  1. WHAT IS SEARCHED. Some text can never answer a question about a paper's content, but it still
     won places in the top ten: author lists, acknowledgements, data-availability links.
  2. WHAT A CHUNK KNOWS ABOUT ITSELF. A passage from the RAGAS paper may never say "RAGAS", so a
     question naming it could not find that passage. Each chunk now has a header: "title - section".

Keeping v0's sizes is deliberate. The passages stay the same, so a paper that published answers
already cite can be given headers in place, without new chunk ids and without re-drafting.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace

from litlens_core.chunking import HARD_LIMIT, Chunk, ChunkerV0, TokenCounter
from litlens_core.document import Block

# ── 1. What is searched ─────────────────────────────────────────────────────────────────────

# Whole headings only. "Funding" is end matter; "Funding gaps in public health" is a real section.
# Left out on purpose, because they can hold real content: "Contributions" (often the paper's own
# claims), "Ethics", "Limitations", "Supplementary Information", "Appendix".
_END_MATTER_NAMES = (
    r"acknowledge?ments?",
    r"funding(?: (?:statement|information|sources?))?",
    r"(?:credit )?author(?:s['’]?|['’]s)?(?:ship)? contributions?(?: statement)?",
    r"(?:declaration of )?(?:competing|conflicts?(?: of)?|conflicting) (?:financial )?interests?"
    r"(?: statement)?",
    r"declarations? of interests?",
    r"(?:data|code|materials?)(?:(?:,| and|, and| &) (?:data|code|materials?))* availability"
    r"(?: statement)?",
    r"availability of (?:data|code|materials?)(?: and (?:data|code|materials?))?",
    r"(?:licen[cs]e|copyright)(?: (?:information|notice|statement))?",
    r"(?:reprints and )?permissions",
    r"publisher['’]s note",
    r"acm reference format",
    r"orcid ids?",
)
_ONE = "(?:" + "|".join(_END_MATTER_NAMES) + ")"
_END_MATTER = re.compile(
    rf"^\s*(?:(?:\d+(?:\.\d+)*|[ivxlc]+|[a-z])[.)]?\s+)?{_ONE}(?:\s*(?:and|&|,)\s*{_ONE})*\s*[:.]?\s*$",
    re.IGNORECASE,
)


def is_end_matter(section: str | None) -> bool:
    """Acknowledgements, funding, data availability and the like, by their heading."""
    return section is not None and _END_MATTER.match(section) is not None


# Words that running prose is full of and author or affiliation lines are not. "of", "and" and
# "the" are missing on purpose: "Department of Physics and Astronomy, the University of ..." .
_PROSE_TEXT = (
    "we our is are was were be been has have had that this these those which with from by to "
    "it its as on can may not than but between into their they how what when while using"
)
_PROSE_WORDS = frozenset(_PROSE_TEXT.split())
_WORD = re.compile(r"[a-z]+")
#: A first-page block shorter than this is a name, an address, a date or a list of keywords.
MIN_PROSE_WORDS = 25
#: ...and prose uses at least this many different words from the list above.
MIN_PROSE_SIGNS = 3

# If one of these comes first, the parser missed the title and this is already the paper.
_BODY_HEADING = re.compile(r"^\s*(?:\d|abstract\b|summary\b|introduction\b)", re.IGNORECASE)


def reads_as_prose(text: str) -> bool:
    found = _WORD.findall(text.lower())
    return (
        len(found) >= MIN_PROSE_WORDS and len(_PROSE_WORDS.intersection(found)) >= MIN_PROSE_SIGNS
    )


def without_title_page(blocks: Sequence[Block]) -> list[Block]:
    """Drop author and affiliation lines, and keep everything else.

    The section itself is NOT dropped. Many papers print the abstract with no heading, and letters
    (the WASP-39b paper) print their whole text under the title. So only page 1 is looked at, only
    up to the paper's second heading, and only blocks that do not read as prose go.
    """
    kept: list[Block] = []
    headings = 0
    on_title_page = True
    for block in blocks:
        if block.kind == "heading":
            headings += 1
            if headings > 1 or _BODY_HEADING.match(block.text):
                on_title_page = False
        starts_on_first_page = bool(block.boxes) and block.boxes[0].page == 1
        if (
            on_title_page
            and block.kind == "body"
            and starts_on_first_page
            and not reads_as_prose(block.text)
        ):
            continue
        kept.append(block)
    return kept


# ── 2. What a chunk knows about itself ──────────────────────────────────────────────────────

#: The most the header may take of the 510 tokens the embedding model reads. v0's longest passage
#: is 480, so 30 always fits and a passage is never cut to make room.
HEADER_TOKENS = 30
#: The title's share of that; the section gets what is left.
TITLE_TOKENS = 18

# "4.3.2. Unocculted Starspot" and "C.1 Analysis". A lone letter stays: "A first look at ...".
_SECTION_NUMBER = re.compile(r"^\s*(?:\d+(?:\.\d+)*|[A-Z](?:\.\d+)+)[.)]?\s+")


def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).casefold() == " ".join(b.split()).casefold()


def _parts(title: str | None, section: str | None) -> tuple[str, str]:
    title = " ".join((title or "").split())
    section = _SECTION_NUMBER.sub("", " ".join((section or "").split()))
    # Text printed straight under the title has the title as its section; say it once.
    return title, "" if _same(title, section) else section


def _join(title: str, section: str) -> str:
    return " — ".join(part for part in (title, section) if part)


def header(title: str | None, section: str | None) -> str:
    """The full header, for KEYWORD search. Stored beside the passage, never inside it.

    `text` must stay exactly what the paper says: it is what we quote, check and highlight.
    Length does no harm here, because the header's words carry a lower weight in `fts`.
    """
    return _join(*_parts(title, section))


def _first_tokens(text: str, count: TokenCounter, limit: int) -> str:
    """As many whole words from the start of `text` as fit."""
    words = text.split()
    while words and count(" ".join(words)) > limit:
        words.pop()
    return " ".join(words)


def embedding_text(title: str | None, section: str | None, text: str, count: TokenCounter) -> str:
    """What the MEANING search reads: a short header, then the passage.

    Short, because every chunk of a paper gets the same title. The more of the text it takes up,
    the more alike a paper's chunks look, and the less search can tell the right one from the rest.
    """
    full_title, full_section = _parts(title, section)
    short_title = _first_tokens(full_title, count, TITLE_TOKENS)
    short_section = full_section
    while short_section and count(_join(short_title, short_section)) > HEADER_TOKENS:
        short_section = " ".join(short_section.split()[:-1])
    head = _join(short_title, short_section)
    if not head:
        return text
    together = f"{head}\n{text}"
    # The model silently drops what it cannot read. Losing the header is better than losing text.
    return together if count(together) <= HARD_LIMIT else text


# ── The chunker ─────────────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ChunkerV1:
    version: str = "v1"
    sizes: ChunkerV0 = field(default_factory=ChunkerV0)

    def chunk(self, blocks: Sequence[Block], count: TokenCounter) -> list[Chunk]:
        chunks = self.sizes.chunk(without_title_page(blocks), count)
        # End matter is flagged like References, not deleted: `hybrid_search` already leaves
        # flagged chunks out, and a flag can be undone without parsing the paper again.
        return [
            replace(chunk, is_reference=True) if is_end_matter(chunk.section) else chunk
            for chunk in chunks
        ]

"""Chunker v0: turn a parsed paper into the passages that answers will cite (ADR 0016).

This is a placeholder built to a written spec. Chunking is one of the owner's hand-written pieces
(D16): his version replaces `ChunkerV0` behind the same `Chunker` interface, with a new `version`,
and papers are re-run (R15).

The rules:

* A chunk never crosses a section boundary.
* No chunk may exceed gte-small's input (512 tokens, two of which are the model's own markers).
  Chunks aim for 300 to 400 tokens; neighbours inside a section share about 50.
* Tables are chunks of their own, with their caption. Headers, footers and page numbers go.
* References sections are kept but flagged, so retrieval can leave them out.
* Every chunk keeps its pages and the boxes of the text it came from.

Tokens are counted by a function passed in, so this module needs no tokenizer and the API's
bundle stays small. The worker passes gte-small's own tokenizer.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from litlens_core.document import Block, Box

#: Tokens in a text, not counting the model's [CLS] and [SEP] markers.
TokenCounter = Callable[[str], int]

ChunkKind = Literal["body", "table", "caption"]

#: gte-small reads 512 tokens and silently drops the rest; two are [CLS] and [SEP].
MODEL_TOKEN_LIMIT = 512
HARD_LIMIT = MODEL_TOKEN_LIMIT - 2

_REFERENCES = re.compile(
    r"^\s*(?:(?:\d+|[ivxlc]+|[a-z])[.)]?\s+)?(?:references|bibliography|works cited)\s*:?\s*$",
    re.IGNORECASE,
)
# A sentence ends at . ! or ? (maybe closing a bracket or quote) followed by a space and
# something that can start a sentence. Imperfect ("et al. 2023"), which only moves a cut.
_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]*[A-Z0-9])")


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    section: str | None
    kind: ChunkKind
    is_reference: bool
    text: str
    page_start: int
    page_end: int
    boxes: tuple[Box, ...]


class Chunker(Protocol):
    @property
    def version(self) -> str:
        """Stored with every chunk, so papers chunked by an older version can be found."""
        ...

    def chunk(self, blocks: Sequence[Block], count: TokenCounter) -> list[Chunk]: ...


def is_references(section: str | None) -> bool:
    return section is not None and _REFERENCES.match(section) is not None


def sentences(text: str) -> list[str]:
    return [part for part in _SENTENCE_END.split(text.strip()) if part]


@dataclass(frozen=True)
class _Piece:
    """Some words from one block, with their token count."""

    text: str
    tokens: int
    block: int


def _split_word(word: str, count: TokenCounter, limit: int) -> Iterator[str]:
    """A single "word" longer than a whole chunk (a URL, a broken line of symbols): halve it."""
    if count(word) <= limit or len(word) < 2:
        yield word
        return
    middle = len(word) // 2
    yield from _split_word(word[:middle], count, limit)
    yield from _split_word(word[middle:], count, limit)


def _fit(text: str, block: int, count: TokenCounter, limit: int) -> Iterator[_Piece]:
    """`text` as one piece if it fits within `limit` tokens, else as several that do."""
    tokens = count(text)
    if tokens <= limit:
        if tokens:
            yield _Piece(text, tokens, block)
        return
    words: list[str] = []
    total = 0
    for whole in text.split():
        for word in _split_word(whole, count, limit):
            size = count(word)
            if words and total + size > limit:
                yield _Piece(" ".join(words), total, block)
                words, total = [], 0
            words.append(word)
            total += size
    if words:
        yield _Piece(" ".join(words), total, block)


def _tail(pieces: Sequence[_Piece], count: TokenCounter, budget: int) -> list[_Piece]:
    """The last words of `pieces`, up to `budget` tokens: the overlap into the next chunk."""
    kept: list[_Piece] = []
    left = budget
    for piece in reversed(pieces):
        if piece.tokens <= left:
            kept.append(piece)
            left -= piece.tokens
            continue
        words = piece.text.split()
        taken: list[str] = []
        for word in reversed(words):
            size = count(word)
            if size > left:
                break
            taken.append(word)
            left -= size
        if taken:
            text = " ".join(reversed(taken))
            kept.append(_Piece(text, count(text), piece.block))
        break
    return list(reversed(kept))


def _total(pieces: Sequence[_Piece]) -> int:
    return sum(piece.tokens for piece in pieces)


@dataclass(frozen=True)
class _Draft:
    """A chunk before it has its number: where it starts, and what it holds."""

    first_block: int
    kind: ChunkKind
    text: str
    blocks: tuple[int, ...]


@dataclass(frozen=True)
class ChunkerV0:
    version: str = "v0"
    #: A chunk is closed before it would pass this.
    max_tokens: int = 400
    overlap_tokens: int = 50
    #: A last scrap with fewer new tokens than this joins the chunk before it...
    min_tail_tokens: int = 80
    #: ...if the result stays within this.
    merged_max_tokens: int = 480

    def __post_init__(self) -> None:
        if not (0 <= self.overlap_tokens < self.max_tokens <= self.merged_max_tokens <= HARD_LIMIT):
            raise ValueError("chunk sizes must fit inside the embedding model's input")

    def chunk(self, blocks: Sequence[Block], count: TokenCounter) -> list[Chunk]:
        chunks: list[Chunk] = []
        for section, indexes in _sections(blocks):
            drafts = self._section(blocks, indexes, count)
            for draft in sorted(drafts, key=lambda d: d.first_block):
                boxes = tuple(box for i in draft.blocks for box in blocks[i].boxes)
                pages = [box.page for box in boxes]
                if not pages:
                    # A chunk that cannot be pointed at on a page cannot be cited.
                    continue
                chunks.append(
                    Chunk(
                        ordinal=len(chunks),
                        section=section,
                        kind=draft.kind,
                        is_reference=is_references(section),
                        text=draft.text,
                        page_start=min(pages),
                        page_end=max(pages),
                        boxes=boxes,
                    )
                )
        return chunks

    def _section(
        self, blocks: Sequence[Block], indexes: Sequence[int], count: TokenCounter
    ) -> list[_Draft]:
        drafts: list[_Draft] = []
        flowing: list[int] = []
        captions_used: set[int] = set()
        for position, i in enumerate(indexes):
            block = blocks[i]
            if block.kind == "table":
                # The caption printed just above or below belongs to the table.
                near = [
                    indexes[p]
                    for p in (position - 1, position + 1)
                    if 0 <= p < len(indexes)
                    and blocks[indexes[p]].kind == "caption"
                    and indexes[p] not in captions_used
                ][:1]
                captions_used.update(near)
                drafts.extend(self._table(blocks, i, near, count))
            elif block.kind == "body":
                flowing.append(i)
        for i in indexes:
            if blocks[i].kind == "caption" and i not in captions_used:
                for piece in _fit(blocks[i].text, i, count, self.max_tokens):
                    drafts.append(_Draft(i, "caption", piece.text, (i,)))
        drafts.extend(self._prose(blocks, flowing, count))
        return drafts

    def _table(
        self, blocks: Sequence[Block], table: int, captions: Sequence[int], count: TokenCounter
    ) -> list[_Draft]:
        """One chunk per table; a long one is split between rows."""
        sources = tuple(sorted([table, *captions]))
        lines = [line for i in sources for line in blocks[i].text.split("\n") if line.strip()]
        drafts: list[_Draft] = []
        held: list[str] = []
        total = 0
        for line in lines:
            for piece in _fit(line, table, count, self.max_tokens):
                if held and total + piece.tokens > self.max_tokens:
                    drafts.append(_Draft(sources[0], "table", "\n".join(held), sources))
                    held, total = [], 0
                held.append(piece.text)
                total += piece.tokens
        if held:
            drafts.append(_Draft(sources[0], "table", "\n".join(held), sources))
        return drafts

    def _prose(
        self, blocks: Sequence[Block], indexes: Sequence[int], count: TokenCounter
    ) -> list[_Draft]:
        # Sentences are the unit: a cut falls inside one only if it cannot fit anywhere.
        pieces = [
            piece
            for i in indexes
            for sentence in sentences(blocks[i].text)
            for piece in _fit(sentence, i, count, self.max_tokens - self.overlap_tokens)
        ]
        groups: list[tuple[list[_Piece], int]] = []  # (pieces, how many of them are overlap)
        current: list[_Piece] = []
        carried = 0
        for piece in pieces:
            if len(current) > carried and _total(current) + piece.tokens > self.max_tokens:
                groups.append((current, carried))
                current = _tail(current, count, self.overlap_tokens)
                carried = len(current)
            current.append(piece)
        if len(current) > carried:
            groups.append((current, carried))

        if len(groups) > 1:
            last, overlap = groups[-1]
            new = last[overlap:]
            merged = [*groups[-2][0], *new]
            if _total(new) < self.min_tail_tokens and _total(merged) <= self.merged_max_tokens:
                groups[-2:] = [(merged, groups[-2][1])]

        return [
            _Draft(
                group[0].block,
                "body",
                " ".join(piece.text for piece in group),
                tuple(dict.fromkeys(piece.block for piece in group)),
            )
            for group, _ in groups
        ]


def _sections(blocks: Sequence[Block]) -> Iterator[tuple[str | None, list[int]]]:
    """Runs of blocks under one heading, as block indexes. Headers and footers are left out."""
    section: str | None = None
    held: list[int] = []
    for i, block in enumerate(blocks):
        if block.kind == "header_footer":
            continue
        # A new heading closes the run even if it repeats the last one's words.
        if block.kind == "heading" or block.section != section:
            if held:
                yield section, held
            held = []
            section = block.section
        if block.kind != "heading":
            held.append(i)
    if held:
        yield section, held

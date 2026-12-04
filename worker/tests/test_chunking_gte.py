"""Chunker v0 with gte-small's own tokenizer, on real parser output. Runs without Docling.

The fixture is Docling's output for a CC BY paper (see its "source" field).
"""

import json
import random
from pathlib import Path

import pytest

from litlens_core.chunking import HARD_LIMIT, MODEL_TOKEN_LIMIT, ChunkerV0
from litlens_core.document import Block, Box
from litlens_worker.tokens import count_tokens, tokenizer

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "ragas_docling.json").read_text())
BLOCKS = [
    Block(b["kind"], b["text"], tuple(Box(*box) for box in b["boxes"]), b["section"])
    for b in FIXTURE["blocks"]
]
CHUNKS = ChunkerV0().chunk(BLOCKS, count_tokens)


def model_length(text: str) -> int:
    """What the embedder sees, markers included."""
    return len(tokenizer().encode(text).ids)


def test_the_fixture_is_a_real_paper_with_its_licence_named() -> None:
    assert "CC BY 4.0" in FIXTURE["source"]
    assert len(BLOCKS) > 80


def test_no_chunk_exceeds_the_models_input() -> None:
    assert max(model_length(c.text) for c in CHUNKS) <= MODEL_TOKEN_LIMIT


def test_most_prose_chunks_are_near_the_target() -> None:
    sizes = sorted(count_tokens(c.text) for c in CHUNKS if c.kind == "body" and not c.is_reference)
    assert 300 <= sizes[-1] <= 480
    assert sum(300 <= s <= 480 for s in sizes) >= len(sizes) / 3


def test_sections_tables_and_references_come_through() -> None:
    sections = {c.section for c in CHUNKS}
    assert {"Abstract", "1 Introduction", "6 Conclusions", "References"} <= sections
    assert sum(c.kind == "table" for c in CHUNKS) == 4
    flagged = {c.section for c in CHUNKS if c.is_reference}
    assert flagged == {"References"}


def test_no_page_furniture_and_every_chunk_can_be_pointed_at() -> None:
    assert not any("arXiv:2309.15217v2 [cs.CL]" in c.text for c in CHUNKS)
    for chunk in CHUNKS:
        assert chunk.boxes and 1 <= chunk.page_start <= chunk.page_end <= FIXTURE["page_count"]


def test_neighbours_in_a_section_overlap_by_about_fifty_tokens() -> None:
    pairs = [
        (a, b)
        for a, b in zip(CHUNKS, CHUNKS[1:], strict=False)
        if a.kind == b.kind == "body" and a.section == b.section
    ]
    assert pairs
    for before, after in pairs:
        words = after.text.split()
        shared = max(n for n in range(len(words)) if before.text.endswith(" ".join(words[:n])))
        assert 30 <= count_tokens(" ".join(words[:shared])) <= 50


@pytest.mark.parametrize("seed", range(5))
def test_the_limit_holds_for_hostile_text(seed: int) -> None:
    """Long unbroken strings, other scripts, punctuation runs: each splits into many tokens."""
    pick = random.Random(seed)
    alphabet = ["a", "Z", "9", " ", ".", "-", "|", "é", "漢", "😀", "http://x.y/", "\n"]
    blocks = [
        Block(
            pick.choice(["body", "table", "caption"]),
            "".join(pick.choice(alphabet) for _ in range(pick.randint(1, 6000))),
            (Box(1, 0, 0, 1, 1),),
            pick.choice([None, "A", "B"]),
        )
        for _ in range(8)
    ]
    chunks = ChunkerV0().chunk(blocks, count_tokens)
    assert chunks
    assert max(count_tokens(c.text) for c in chunks) <= HARD_LIMIT

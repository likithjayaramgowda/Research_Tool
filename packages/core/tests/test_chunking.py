"""Chunker v0's rules, with a word counted as a token so the arithmetic is easy to follow.

worker/tests/test_chunking_gte.py checks the same rules with the real tokenizer.
"""

import pytest

from litlens_core.chunking import (
    HARD_LIMIT,
    MODEL_TOKEN_LIMIT,
    ChunkerV0,
    is_references,
    sentences,
)
from litlens_core.document import Block, BlockKind, Box


def words(text: str) -> int:
    return len(text.split())


def block(
    text: str, section: str | None = "1 Introduction", kind: BlockKind = "body", page: int = 1
) -> Block:
    return Block(kind, text, (Box(page, 0.1, 0.1, 0.9, 0.2),), section)


def prose(prefix: str, count: int, length: int = 10) -> str:
    """`count` sentences of `length` words, each word saying where it came from."""
    return " ".join(
        " ".join([f"S{prefix}{i}", *(f"w{prefix}{i}x{j}" for j in range(length - 1))]) + "."
        for i in range(count)
    )


SMALL = ChunkerV0(max_tokens=40, overlap_tokens=10, min_tail_tokens=5, merged_max_tokens=45)


def test_the_limit_leaves_room_for_the_models_two_markers() -> None:
    assert (MODEL_TOKEN_LIMIT, HARD_LIMIT) == (512, 510)
    default = ChunkerV0()
    assert (default.max_tokens, default.overlap_tokens, default.version) == (400, 50, "v0")


@pytest.mark.parametrize(
    "settings",
    [{"max_tokens": 511}, {"merged_max_tokens": 600}, {"overlap_tokens": 400}],
)
def test_sizes_that_could_pass_the_limit_are_refused(settings: dict[str, int]) -> None:
    with pytest.raises(ValueError):
        ChunkerV0(**settings)  # type: ignore[arg-type]


def test_a_chunk_never_crosses_a_section() -> None:
    blocks = [
        block("1 Introduction", kind="heading"),
        block("Short one."),
        block("2 Method", "2 Method", "heading"),
        block("Short two.", "2 Method"),
    ]
    chunks = ChunkerV0().chunk(blocks, words)
    assert [(c.section, c.text) for c in chunks] == [
        ("1 Introduction", "Short one."),
        ("2 Method", "Short two."),
    ]


def test_a_repeated_heading_is_still_a_boundary() -> None:
    blocks = [
        block("Results", "Results", "heading"),
        block("First run.", "Results"),
        block("Results", "Results", "heading"),
        block("Second run.", "Results"),
    ]
    assert [c.text for c in ChunkerV0().chunk(blocks, words)] == ["First run.", "Second run."]


def test_paragraphs_of_a_section_are_packed_together_in_order() -> None:
    chunks = ChunkerV0().chunk(
        [block("First.", page=1), block("Second.", page=2), block("Third.", page=3)], words
    )
    (only,) = chunks
    assert (only.text, only.page_start, only.page_end) == ("First. Second. Third.", 1, 3)
    assert [b.page for b in only.boxes] == [1, 2, 3]


def test_long_sections_split_within_the_limit_with_an_overlap() -> None:
    chunks = SMALL.chunk([block(prose("a", 12))], words)
    assert len(chunks) > 2
    assert all(words(c.text) <= SMALL.merged_max_tokens for c in chunks)
    for before, after in zip(chunks, chunks[1:], strict=False):
        assert before.text.split()[-10:] == after.text.split()[:10]
    # Nothing is lost.
    seen = {w for c in chunks for w in c.text.split()}
    assert seen == set(prose("a", 12).split())


def test_cuts_fall_between_sentences() -> None:
    for chunk in SMALL.chunk([block(prose("a", 12))], words):
        assert chunk.text.endswith(".")


def test_overlap_does_not_reach_into_the_previous_section() -> None:
    blocks = [block(prose("a", 6), "A"), block(prose("b", 6), "B")]
    for chunk in SMALL.chunk(blocks, words):
        assert not ("wa" in chunk.text and "wb" in chunk.text)


def test_a_scrap_at_the_end_joins_the_chunk_before() -> None:
    chunker = ChunkerV0(max_tokens=20, overlap_tokens=5, min_tail_tokens=8, merged_max_tokens=30)
    chunks = chunker.chunk([block(prose("a", 2) + " Tail here.")], words)
    assert len(chunks) == 1
    assert chunks[0].text.endswith("Tail here.")


def test_a_sentence_longer_than_a_chunk_is_split_by_words() -> None:
    chunks = SMALL.chunk([block(" ".join(f"w{i}" for i in range(200)))], words)
    assert all(words(c.text) <= SMALL.merged_max_tokens for c in chunks)
    assert {w for c in chunks for w in c.text.split()} == {f"w{i}" for i in range(200)}


def test_one_enormous_word_is_split_by_characters() -> None:
    def letters(text: str) -> int:
        return len(text.replace(" ", ""))

    chunks = SMALL.chunk([block("x" * 500)], letters)
    assert all(letters(c.text) <= SMALL.merged_max_tokens for c in chunks)


def test_headers_footers_and_headings_are_not_in_any_chunk() -> None:
    blocks = [
        block("Journal of Tests", None, "header_footer"),
        block("1 Introduction", kind="heading"),
        block("The text."),
        block("17", None, "header_footer"),
        block("More text."),
    ]
    assert [c.text for c in ChunkerV0().chunk(blocks, words)] == ["The text. More text."]


def test_a_table_is_its_own_chunk_with_its_caption_and_the_prose_flows_on() -> None:
    blocks = [
        block("Before."),
        block("Table 1: Scores.", kind="caption"),
        block("model | score\na | 1", kind="table"),
        block("After."),
    ]
    chunks = ChunkerV0().chunk(blocks, words)
    assert [(c.kind, c.text) for c in chunks] == [
        ("body", "Before. After."),
        ("table", "Table 1: Scores.\nmodel | score\na | 1"),
    ]
    assert [c.ordinal for c in chunks] == [0, 1]
    assert len(chunks[1].boxes) == 2


def test_a_caption_belongs_to_one_table_only() -> None:
    blocks = [
        block("one | 1", kind="table"),
        block("Table 1: Between.", kind="caption"),
        block("two | 2", kind="table"),
    ]
    texts = [c.text for c in ChunkerV0().chunk(blocks, words)]
    assert sum("Between" in t for t in texts) == 1


def test_a_figure_caption_is_a_chunk_of_its_own() -> None:
    chunks = ChunkerV0().chunk([block("Prose."), block("Figure 1: A.", kind="caption")], words)
    assert [(c.kind, c.text) for c in chunks] == [("body", "Prose."), ("caption", "Figure 1: A.")]


def test_a_long_table_splits_between_rows() -> None:
    rows = "\n".join(f"row{i} | a b c d e f g h" for i in range(20))
    chunks = SMALL.chunk([block(rows, kind="table")], words)
    assert len(chunks) > 1 and all(c.kind == "table" for c in chunks)
    assert "\n".join(c.text for c in chunks) == rows
    assert all(words(c.text) <= SMALL.max_tokens for c in chunks)


@pytest.mark.parametrize(
    "heading",
    ["References", "REFERENCES", "Bibliography", "7. References", "VII. References", "Works Cited"],
)
def test_reference_sections_are_flagged(heading: str) -> None:
    (chunk,) = ChunkerV0().chunk([block("Doe, J. 2024.", heading)], words)
    assert chunk.is_reference


@pytest.mark.parametrize(
    "heading", [None, "Reference-free evaluation", "A Appendix", "1 Introduction"]
)
def test_other_sections_are_not(heading: str | None) -> None:
    assert not is_references(heading)


def test_text_without_a_position_cannot_be_cited_and_is_left_out() -> None:
    assert ChunkerV0().chunk([Block("body", "Floating.", (), None)], words) == []


def test_sentences_split_at_ends_not_at_decimals() -> None:
    assert sentences("It scored 0.95 overall. Then (see 2) it fell! why? Because.") == [
        "It scored 0.95 overall.",
        "Then (see 2) it fell! why?",
        "Because.",
    ]


def test_nothing_in_gives_nothing_out() -> None:
    assert ChunkerV0().chunk([], words) == []

"""Chunker v1: what it leaves out, what it must never leave out, and the header."""

import pytest

from litlens_core.chunking import HARD_LIMIT, ChunkerV0
from litlens_core.chunking_v1 import (
    HEADER_TOKENS,
    ChunkerV1,
    embedding_text,
    header,
    is_end_matter,
)
from litlens_core.document import Block, BlockKind, Box

TITLE = "Early Release Science of the exoplanet WASP-39b with JWST NIRSpec PRISM"
ABSTRACT = (
    "Transmission spectroscopy of exoplanets has revealed signatures of water vapour and aerosols. "
    "Here we report the spectrum of WASP-39b, which was observed with JWST, and we show that it "
    "is explained by a cloudy atmosphere."
)


def words(text: str) -> int:
    return len(text.split())


def block(text: str, section: str | None, kind: BlockKind = "body", page: int = 1) -> Block:
    return Block(kind, text, (Box(page, 0.1, 0.1, 0.9, 0.2),), section)


@pytest.mark.parametrize(
    "heading",
    [
        "Acknowledgements", "ACKNOWLEDGMENTS", "7 Acknowledgement", "Funding", "Funding statement",
        "Author contributions", "Authors' contributions", "Authors’ Contributions",
        "CRediT authorship contribution statement", "Competing interests", "Conflict of interest",
        "Conflicts of Interest", "Declaration of competing interest", "Data Availability",
        "Data availability statement", "Code availability", "Data and code availability",
        "Availability of data and materials", "A. Data Availability", "License", "Licence.",
        "Acknowledgements and Funding", "Declaration of interests",
    ],
)  # fmt: skip
def test_end_matter_is_recognised(heading: str) -> None:
    assert is_end_matter(heading)


@pytest.mark.parametrize(
    "heading",
    [
        None, "Contributions", "Our contributions", "Funding gaps in public health", "Data",
        "Interests of remote workers", "Availability of remote jobs", "Limitations", "Ethics",
        "Data availability in low-income countries", "Appendix", "Conclusion", TITLE,
    ],
)  # fmt: skip
def test_real_sections_are_not_end_matter(heading: str | None) -> None:
    assert not is_end_matter(heading)


def test_end_matter_is_flagged_and_what_follows_it_is_not() -> None:
    chunks = ChunkerV1().chunk(
        [
            block("6 Conclusion", "6 Conclusion", "heading"),
            block("It works.", "6 Conclusion"),
            block("Data Availability", "Data Availability", "heading"),
            block("See https://example.org/data.", "Data Availability"),
            block("A Proofs", "A Proofs", "heading"),
            block("The proof.", "A Proofs"),
        ],
        words,
    )
    assert [(c.section, c.is_reference) for c in chunks] == [
        ("6 Conclusion", False),
        ("Data Availability", True),
        ("A Proofs", False),
    ]


def test_author_lines_go_and_an_abstract_with_no_heading_stays() -> None:
    chunks = ChunkerV1().chunk(
        [
            block(TITLE, TITLE, "heading"),
            block("Z. Rustamkulov, D. K. Sing, S. Mukherjee", TITLE),
            block(
                "1 Department of Earth and Planetary Sciences, Johns Hopkins University, "
                "Baltimore, MD, USA. 2 Department of Physics and Astronomy, the University of "
                "California, Santa Cruz, CA, USA. 3 School of Physics, University of Bristol, UK.",
                TITLE,
            ),
            block(ABSTRACT, TITLE),
        ],
        words,
    )
    assert [c.text for c in chunks] == [ABSTRACT]


def test_a_letter_printed_under_its_title_keeps_everything_after_page_one() -> None:
    """The WASP-39b paper: published answers cite p. 8, whose section is the paper's title."""
    chunks = ChunkerV1().chunk(
        [
            block(TITLE, TITLE, "heading"),
            block(ABSTRACT, TITLE),
            block("Na is at 19σ.", TITLE, page=8),
            block("Fig. 1: The spectrum.", TITLE, "caption", page=1),
        ],
        words,
    )
    text = " ".join(c.text for c in chunks)
    assert "Na is at 19σ." in text
    assert "Fig. 1: The spectrum." in text


@pytest.mark.parametrize("first", ["1 Introduction", "Abstract", "INTRODUCTION"])
def test_if_the_title_was_missed_the_first_section_is_left_alone(first: str) -> None:
    blocks = [block(first, first, "heading"), block("A short opening line.", first)]
    assert [c.text for c in ChunkerV1().chunk(blocks, words)] == ["A short opening line."]


def test_short_lines_after_the_second_heading_stay() -> None:
    blocks = [
        block(TITLE, TITLE, "heading"),
        block("Highlights", "Highlights", "heading"),
        block("Clouds are present.", "Highlights"),
    ]
    assert [c.text for c in ChunkerV1().chunk(blocks, words)] == ["Clouds are present."]


def test_passages_are_exactly_v0s_when_there_is_nothing_to_leave_out() -> None:
    """In-place headers rely on this: same passages, so published citations keep their ids."""
    long = " ".join(f"Sentence {i} says that it is so with care." for i in range(200))
    blocks = [block("2 Method", "2 Method", "heading"), block(long, "2 Method")]
    assert ChunkerV1().chunk(blocks, words) == ChunkerV0().chunk(blocks, words)


@pytest.mark.parametrize(
    ("title", "section", "expected"),
    [
        ("Ragas", "3.1 Faithfulness", "Ragas — Faithfulness"),
        ("Ragas", "4.3.2. Unocculted Starspot", "Ragas — Unocculted Starspot"),
        ("Ragas", "C.1 ANALYSIS", "Ragas — ANALYSIS"),
        ("Ragas", "A first look", "Ragas — A first look"),
        (TITLE, TITLE.upper(), TITLE),
        ("Ragas", None, "Ragas"),
        (None, "Results", "Results"),
        (None, None, ""),
    ],
)
def test_the_header(title: str | None, section: str | None, expected: str) -> None:
    assert header(title, section) == expected


def test_the_embedded_header_is_short_and_the_passage_is_whole() -> None:
    title = " ".join(f"t{i}" for i in range(60))
    section = " ".join(f"s{i}" for i in range(60))
    head, passage = embedding_text(title, section, "The passage.", words).split("\n")
    assert passage == "The passage."
    assert words(head) <= HEADER_TOKENS
    assert "t0" in head and "s0" in head  # a long title does not push the section out


def test_v0s_longest_passage_still_fits_with_a_header() -> None:
    passage = " ".join(["w"] * ChunkerV0().merged_max_tokens)
    title, section = " ".join(["t"] * 60), " ".join(["s"] * 60)
    joined = embedding_text(title, section, passage, words)
    assert joined != passage
    assert words(joined) <= HARD_LIMIT


def test_without_room_the_header_goes_not_the_passage() -> None:
    passage = " ".join(["w"] * HARD_LIMIT)
    assert embedding_text("Ragas", "Results", passage, words) == passage


def test_nothing_known_means_no_header() -> None:
    assert embedding_text(None, None, "The passage.", words) == "The passage."

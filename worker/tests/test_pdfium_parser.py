"""The fallback parser on small generated papers."""

import pytest

import pdfs
from litlens_core.chunking import ChunkerV0
from litlens_core.document import Box
from litlens_worker.pdfium_parser import (
    Line,
    PdfiumParser,
    blocks_from,
    headers_and_footers,
    join_lines,
    line_kind,
    page_lines,
)
from litlens_worker.preflight import open_pdf
from litlens_worker.tokens import count_tokens


def line(text: str, y0: float = 0.5, size: float = 10, page: int = 1, x0: float = 0.1) -> Line:
    return Line(text, page, x0, y0, x0 + 0.5, y0 + 0.012, size)


def test_lines_carry_positions_from_the_top_left() -> None:
    document = open_pdf(pdfs.build([[pdfs.Line("Near the top of the page", 772, 10, 61.2)]]))
    (found,) = page_lines(document[0], 1)
    document.close()
    assert found.text == "Near the top of the page" and found.size == 10
    assert found.x0 == pytest.approx(0.1, abs=0.01) and found.y0 < 0.03 and found.y1 < 0.04
    assert found.box == Box(1, found.x0, found.y0, found.x1, found.y1)


def test_a_paper_comes_out_as_headings_paragraphs_captions_and_furniture() -> None:
    steps: list[float] = []
    parsed = PdfiumParser().parse(pdfs.normal(4), 4, steps.append)
    assert steps == [0.25, 0.5, 0.75, 1.0]
    assert parsed.page_count == 4 and parsed.parser.startswith("pypdfium2 ")
    kinds = [(b.kind, b.section) for b in parsed.blocks]
    assert ("heading", "1 Introduction") in kinds and ("caption", "2 Method") in kinds
    furniture = {b.text for b in parsed.blocks if b.kind == "header_footer"}
    assert furniture == {"A Test Journal of Retrieval", "1", "2", "3", "4"}
    chunks = ChunkerV0().chunk(parsed.blocks, count_tokens)
    assert {c.section for c in chunks if c.is_reference} == {"References"}
    assert not any("A Test Journal" in c.text for c in chunks)
    assert parsed.metadata.title is None  # not this parser's to say


def test_page_furniture_is_numbers_repeats_and_sideways_stamps() -> None:
    lines = [
        line("Running head 1", 0.02, page=1),
        line("Running head 2", 0.02, page=2),
        line("Running head 3", 0.02, page=3),
        line("A one-off line at the top", 0.02),
        line("12", 0.97),
        line("page 3 of 9", 0.97),
        line("In the middle", 0.5),
        Line("arXiv:1234.5678", 1, 0.02, 0.3, 0.05, 0.7, 20),
    ]
    assert headers_and_footers(lines, 3) == {0, 1, 2, 4, 5, 7}


@pytest.mark.parametrize(
    ("text", "size", "kind"),
    [
        ("Related Work", 12, "heading"),
        ("References", 10, "heading"),
        ("3.1 Retrieval setup", 10.5, "heading"),
        ("Table 2: Results", 9, "caption"),
        ("Fig. 3. The process.", 9, "caption"),
        ("An ordinary line of text", 10, "body"),
        ("A large line ending like a sentence.", 14, "body"),
        ("CR", 14, "body"),
        ("100 - SK", 14, "body"),
    ],
)
def test_line_kinds(text: str, size: float, kind: str) -> None:
    assert line_kind(line(text, size=size), 10) == kind


def test_close_lines_make_one_block_and_a_gap_starts_another() -> None:
    lines = [line("one", 0.300), line("two", 0.315), line("three", 0.40)]
    blocks = blocks_from(lines, 1)
    assert [(b.text, len(b.boxes)) for b in blocks] == [("one two", 2), ("three", 1)]


def test_words_split_across_lines_are_rejoined() -> None:
    assert join_lines(["retrie­", "val and gen-", "eration of GPT-", "4"]) == (
        "retrieval and generation of GPT- 4"
    )

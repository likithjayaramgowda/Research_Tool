import pytest

from litlens_core.document import Block, BlockKind, Box
from litlens_worker.headings import (
    assign_sections,
    false_headings,
    find_doi,
    find_title,
    is_numbered,
    metadata_from,
)

TITLE = "ARES: An Automated Evaluation Framework"


def block(text: str, kind: BlockKind = "body", page: int = 1) -> Block:
    return Block(kind, text, (Box(page, 0, 0, 1, 1),), None)


def test_numbered_headings() -> None:
    assert all(map(is_numbered, ["1 Introduction", "3.2 Setup", "IV. Results", "2. Method"]))
    assert not any(map(is_numbered, ["Abstract", "A Appendix", "2023", "I think"]))


@pytest.mark.parametrize(
    ("headings", "title"),
    [
        ([TITLE, "Abstract"], TITLE),
        ([TITLE, "Someone Name", "1 Introduction"], TITLE),
        ([TITLE], None),  # nothing after it says where the body starts
        (["Abstract", "1 Introduction"], None),
        (["1 Introduction", "Abstract"], None),
        (["Research Article", "Abstract"], None),  # two words: a banner, not a title
        ([], None),
    ],
)
def test_a_title_only_when_page_one_shows_it(headings: list[str], title: str | None) -> None:
    assert find_title(headings) == title


def paper() -> list[Block]:
    return [
        block(TITLE, "heading"),
        block("Jon Saad-Falcon"),
        block("Christopher Potts", "heading"),
        block("Abstract", "heading"),
        block("We evaluate."),
        block("1 Introduction", "heading"),
        block("Retrieval is popular."),
        block("Matei Zaharia", "heading"),
        block("Databricks"),
        block("page 1", "header_footer"),
        block("2 Related Work", "heading", page=2),
        block("Limitations Of Prior Work", "heading", page=2),
        block("Others did things.", page=2),
    ]


def test_author_names_do_not_become_sections() -> None:
    assert false_headings(paper(), TITLE) == {2, 7}
    sectioned, title = assign_sections(paper())
    assert title == TITLE
    by_text = {b.text: (b.kind, b.section) for b in sectioned}
    assert by_text["Jon Saad-Falcon"] == ("body", None)  # the title is not a section
    assert by_text["Christopher Potts"] == ("body", None)
    assert by_text["Databricks"] == ("body", "1 Introduction")
    assert by_text["page 1"] == ("header_footer", None)
    # Beyond page one an unnumbered heading is believed.
    assert by_text["Others did things."] == ("body", "Limitations Of Prior Work")


def test_a_paper_without_numbers_keeps_all_its_headings() -> None:
    blocks = [
        block(TITLE, "heading"),
        block("Participants", "heading"),
        block("Abstract", "heading"),
    ]
    assert false_headings(blocks, TITLE) == set()


@pytest.mark.parametrize(
    ("texts", "doi"),
    [
        (["https://doi.org/10.1145/3637528.3671470."], "10.1145/3637528.3671470"),
        (["DOI: 10.1000/abc-1 and again doi:10.1000/abc-1"], "10.1000/abc-1"),
        (["doi:10.1000/one", "doi:10.1000/two"], None),  # which is its own? do not guess
        (["version 10.1000/looks-like-one"], None),
        (["no identifier"], None),
    ],
)
def test_a_doi_only_if_page_one_marks_exactly_one(texts: list[str], doi: str | None) -> None:
    assert find_doi([block(t) for t in texts]) == doi


def test_a_doi_in_the_references_is_someone_elses() -> None:
    assert find_doi([block("doi:10.1000/cited", page=9)]) is None


def test_nothing_else_is_ever_filled_in() -> None:
    found = metadata_from([block("Published at ACL 2024 by Jane Doe")], TITLE)
    assert (found.title, found.authors, found.year, found.journal, found.doi) == (
        TITLE,
        (),
        None,
        None,
        None,
    )

"""Which passages a card is written from: the lead, and appendices by heading (slice 3.1).

The texts are the shapes found in the 30 demo papers: an author list, affiliations, an abstract
that shares a passage with the author block, and a paper that prints all its text under its title.
"""

from __future__ import annotations

import pytest

from litlens_core.cards import (
    LeadCandidate,
    appendix_chunk_ids,
    is_appendix_heading,
    is_limitation_heading,
    lead_chunk_id,
    limitation_chunk_ids,
    outside_appendices,
    reads_as_prose,
)

PROSE = (
    "Retrieval-augmented generation has become a standard approach for grounding language "
    "models. However, evaluating such systems is hard because the retrieved context and the "
    "answer must both be judged. We introduce a framework that scores each part separately, and "
    "we show that it agrees with human raters on three benchmarks."
)
AUTHORS = (
    "Jon Saad-Falcon Stanford University ∗ jonsaadfalcon@stanford.edu Christopher Potts "
    "Stanford University cgpotts@stanford.edu Omar Khattab Stanford University Matei Zaharia "
    "Databricks and UC Berkeley matei@databricks.com"
)
AFFILIATIONS = (
    "USA. 10Space Telescope Science Institute, Baltimore, MD 21218, USA. 11Carnegie Earth & "
    "Planets Laboratory, Washington, DC 20015, USA. 12University of Chicago, Chicago, IL 60637, "
    "USA. 13Johns Hopkins University, Baltimore, MD 21218, USA. 14Cornell University, Ithaca"
)
TABLE = "Year | Obs | All waste | Trash | Food | Plastic | Textile | Metal | " + "1 | 2 | 3 | " * 20


def chunk(n: int, text: str, section: str | None = None, reference: bool = False) -> LeadCandidate:
    return LeadCandidate(f"c{n}", n, section, text, reference)


# ── reads as prose ──────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (PROSE, True),
        (AUTHORS, False),
        (AFFILIATIONS, False),
        (TABLE, False),
        ("Too short to be prose. It has two sentences though.", False),
        ("", False),
    ],
)
def test_prose_has_common_words_and_sentences_and_a_list_of_names_does_not(
    text: str, expected: bool
) -> None:
    assert reads_as_prose(text) is expected


def test_an_author_block_followed_by_the_abstract_still_reads_as_prose() -> None:
    assert reads_as_prose("Darja Smite 1,2 , Nils Moe 2,1 , Maria Baldassarre 3 " + PROSE * 2)


def test_a_passage_with_few_sentence_ends_is_not_prose() -> None:
    assert not reads_as_prose(" ".join(["the of and word"] * 20))


# ── the lead passage ────────────────────────────────────────────────────────────────────────
def test_the_abstract_is_the_lead_when_a_section_is_named_abstract() -> None:
    other = PROSE.replace("Retrieval", "A different")
    chunks = [chunk(0, AUTHORS), chunk(1, other), chunk(2, PROSE, "ABSTRACT")]
    assert lead_chunk_id(chunks) == "c2"  # not the first prose passage


@pytest.mark.parametrize("name", ["Abstract", "ABSTRACT", " abstract ", "Abstract."])
def test_the_abstract_heading_is_matched_loosely(name: str) -> None:
    assert lead_chunk_id([chunk(0, PROSE.upper().lower()), chunk(1, PROSE, name)]) == "c1"


def test_without_an_abstract_the_first_passage_that_reads_as_prose_leads() -> None:
    chunks = [chunk(0, AUTHORS), chunk(1, AFFILIATIONS), chunk(2, PROSE), chunk(3, PROSE)]
    assert lead_chunk_id(chunks) == "c2"


def test_a_passage_under_the_papers_own_title_leads_if_it_is_prose() -> None:
    title = "Early Release Science of the exoplanet WASP-39b with JWST"
    chunks = [chunk(0, AUTHORS, title), chunk(1, AFFILIATIONS, title), chunk(2, PROSE, title)]
    assert lead_chunk_id(chunks) == "c2"


def test_an_abstract_that_is_not_prose_is_skipped_for_the_first_that_is() -> None:
    chunks = [chunk(0, PROSE), chunk(1, AUTHORS, "Abstract")]
    assert lead_chunk_id(chunks) == "c0"


def test_end_matter_never_leads_and_order_is_by_ordinal_not_by_list_position() -> None:
    chunks = [chunk(5, PROSE), chunk(1, PROSE.replace("Retrieval", "Dense"), None, True)]
    assert lead_chunk_id(chunks) == "c5"
    assert lead_chunk_id([chunk(3, PROSE), chunk(2, PROSE.upper().lower())]) == "c2"


def test_a_paper_with_no_prose_has_no_lead() -> None:
    assert lead_chunk_id([chunk(0, AUTHORS), chunk(1, TABLE)]) is None
    assert lead_chunk_id([]) is None


# ── appendix headings ───────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "heading",
    [
        "Appendix",
        "APPENDIX",
        "Appendix S4 TEAOR industry",
        'Web Appendix for "A new equilibrium"',
        "A Appendix",
        "A.1 Fine-tuning Configuration",
        "A. DATA REDUCTION",
        "B.1 Screening Survey Results",
        "D Offline Indexing",
        "S2.1 Summary statistics",
        "Supporting Information",
        "Supplementary Methods",
        "Table S2. False positive assessment",
    ],
)
def test_headings_that_open_an_appendix(heading: str) -> None:
    assert is_appendix_heading(heading)


@pytest.mark.parametrize(
    "heading",
    [
        None,
        "",
        "Abstract",
        "1 Introduction",
        "4.1 Baseline Difference-in-Differences",
        "Methods",
        "Materials and Methods",
        "References",
        "A new equilibrium",
        "A first look at rocky exoplanets",
        "Limitations",
        "7 Limitations",
        "Data Availability",
    ],
)
def test_headings_that_do_not(heading: str | None) -> None:
    assert not is_appendix_heading(heading)


def test_a_heading_equal_to_the_papers_title_is_never_an_appendix() -> None:
    title = "A Water-Rich Atmosphere on a Rocky Planet"
    assert not is_appendix_heading(title, title) and is_appendix_heading(title)
    assert not is_appendix_heading(title.upper(), f"  {title} ")


# ── appendix runs ───────────────────────────────────────────────────────────────────────────
def outline(*headings: str | None) -> list[tuple[str, int, str | None]]:
    return [(f"c{i}", i, h) for i, h in enumerate(headings)]


def test_an_appendix_runs_from_its_heading_through_unnamed_sections_to_a_numbered_one() -> None:
    rows = outline("1 Intro", "2 Method", "APPENDIX", "Instructions", "Demonstrations", "3 Back")
    assert appendix_chunk_ids(rows) == {"c2", "c3", "c4"}


def test_methods_printed_after_the_references_are_not_an_appendix() -> None:
    rows = outline("Introduction", "Results", "References", "Methods", "Data Availability")
    assert appendix_chunk_ids(rows) == set()


def test_an_appendix_after_methods_after_references_starts_only_at_its_own_heading() -> None:
    rows = outline("Results", "References", "Methods", "A.1 Prompts", "Sample text")
    assert appendix_chunk_ids(rows) == {"c3", "c4"}


def test_a_chunk_without_a_heading_inside_an_appendix_stays_inside() -> None:
    assert appendix_chunk_ids(outline("Results", "A.1 Prompts", None, None)) == {"c1", "c2", "c3"}
    assert appendix_chunk_ids(outline("Results", None, "Discussion")) == set()


def test_rows_are_read_in_ordinal_order_whatever_order_they_come_in() -> None:
    rows = [("c2", 2, None), ("c0", 0, "Results"), ("c1", 1, "Appendix")]
    assert appendix_chunk_ids(rows) == {"c1", "c2"}


def test_the_papers_title_as_a_heading_does_not_open_an_appendix() -> None:
    title = "A Survey of Methods"
    rows = [("c0", 0, title), ("c1", 1, title)]
    assert appendix_chunk_ids(rows, title) == set()
    assert appendix_chunk_ids(rows) == {"c0", "c1"}  # without the title it would look like "A ..."


# ── preferring passages outside appendices ──────────────────────────────────────────────────
def test_outside_passages_come_first_and_keep_their_order() -> None:
    ranked = ["a1", "m1", "a2", "m2", "m3", "m4"]
    assert outside_appendices(ranked, {"a1", "a2"}, 3) == ["m1", "m2", "m3"]


def test_an_appendix_is_used_only_when_nothing_else_was_found() -> None:
    assert outside_appendices(["a1", "a2", "a3", "a4"], {"a1", "a2", "a3", "a4"}, 3) == [
        "a1",
        "a2",
        "a3",
    ]
    assert outside_appendices(["a1", "m1"], {"a1"}, 3) == ["m1"]  # one outside: appendix left out


def test_no_hits_gives_no_passages() -> None:
    assert outside_appendices([], {"a1"}, 3) == []


# ── sections that state limitations ─────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "heading",
    [
        "Limitations",
        "7 Limitations",
        "H Limitations",
        "5.7 Limitations",
        "Limitation",
        "Limitations and Future Work",
        "8.3 Future Work and Limitations",
        "Threats to Validity",
        "5.3 Threats to Validity",
        "FUTURE WORK",
        "Caveats",
    ],
)
def test_headings_that_name_limitations(heading: str) -> None:
    assert is_limitation_heading(heading)


@pytest.mark.parametrize(
    "heading", [None, "", "Results", "Related Work", "Conclusion", "Delimitation", "Futurework"]
)
def test_headings_that_do_not_name_limitations(heading: str | None) -> None:
    assert not is_limitation_heading(heading)


def test_the_first_two_limitation_passages_come_in_reading_order() -> None:
    rows = [
        ("c5", 5, "Limitations"),
        ("c1", 1, "Results"),
        ("c3", 3, "Threats to Validity"),
        ("c9", 9, "H Limitations"),
    ]
    assert limitation_chunk_ids(rows) == ["c3", "c5"]
    assert limitation_chunk_ids([("c1", 1, "Results")]) == []
    assert limitation_chunk_ids([]) == []

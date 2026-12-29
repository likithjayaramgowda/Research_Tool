"""Which passages a card is written from: the lead, and appendices by heading (slice 3.1).

The texts are the shapes found in the 30 demo papers: an author list, affiliations, an abstract
that shares a passage with the author block, and a paper that prints all its text under its title.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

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
        "S2.1 Summary statistics",
        "Supporting Information",
        "Supplementary Methods",
        "Table S2. False positive assessment",
    ],
)
def test_headings_that_say_by_themselves_that_an_appendix_starts(heading: str) -> None:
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
        # a single letter says nothing by itself: it depends on where it is
        "A.1 Fine-tuning Configuration",
        "A Simple Baseline",
        "D Offline Indexing",
        "I. INTRODUCTION",
        "V. RESULTS",
    ],
)
def test_headings_that_do_not_say_so_by_themselves(heading: str | None) -> None:
    assert not is_appendix_heading(heading)


def test_a_heading_equal_to_the_papers_title_is_never_an_appendix() -> None:
    title = "Appendix of a Paper"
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
    rows = outline("Results", "References", "A.1 Prompts", None, None)
    assert appendix_chunk_ids(rows) == {"c2", "c3", "c4"}
    assert appendix_chunk_ids(outline("Results", None, "Discussion")) == set()


def test_rows_are_read_in_ordinal_order_whatever_order_they_come_in() -> None:
    rows = [("c2", 2, None), ("c0", 0, "Results"), ("c1", 1, "Appendix")]
    assert appendix_chunk_ids(rows) == {"c1", "c2"}


def test_the_papers_title_as_a_heading_does_not_open_an_appendix() -> None:
    title = "Appendix Methods Compared"
    rows = [("c0", 0, title), ("c1", 1, title)]
    assert appendix_chunk_ids(rows, title) == set()
    assert appendix_chunk_ids(rows) == {"c0", "c1"}  # without the title it reads as an appendix


# ── a single letter: only after References or an Appendix heading, or in a run A, B, C ───────
def test_roman_numbered_main_headings_are_never_an_appendix() -> None:
    rows = outline(
        "I. INTRODUCTION", "II. METHOD", "A. Data", "B. Model", "III. RESULTS", "A. Setup",
        "B. Findings", "IV. CONCLUSION", "V. RESULTS", "REFERENCES",
    )  # fmt: skip
    assert appendix_chunk_ids(rows) == set()


def test_a_roman_main_heading_without_a_full_stop_is_main_before_the_references() -> None:
    assert appendix_chunk_ids(outline("I Introduction", "II Method", "V Results")) == set()


def test_the_letter_i_after_the_references_is_an_appendix_letter_not_a_roman_numeral() -> None:
    rows = outline("1 Intro", "References", "H Limitations", "I Potential Negative Impact")
    assert appendix_chunk_ids(rows) == {"c2", "c3"}


def test_a_roman_heading_with_a_full_stop_ends_an_appendix_run() -> None:
    rows = outline("Results", "References", "A Details", "B More", "V. RESULTS", "text")
    assert appendix_chunk_ids(rows) == {"c2", "c3"}


def test_a_lone_a_in_a_paper_without_numbers_is_not_an_appendix() -> None:
    rows = outline("Introduction", "A Simple Baseline", "Results", "Conclusion", "References")
    assert appendix_chunk_ids(rows) == set()


def test_a_lone_a_after_the_references_is_an_appendix() -> None:
    rows = outline("Introduction", "Results", "References", "A Simple Baseline", "text")
    assert appendix_chunk_ids(rows) == {"c3", "c4"}


def test_a_lone_a_after_an_appendix_heading_is_an_appendix() -> None:
    rows = outline("Introduction", "Results", "Appendix", "A Simple Baseline", "B Prompts")
    assert appendix_chunk_ids(rows) == {"c2", "c3", "c4"}


def test_letters_in_order_after_the_main_sections_are_an_appendix_even_with_no_references() -> None:
    rows = outline("1 Intro", "2 Results", "A Details", "A.1 Prompts", "B More", "C Even more")
    assert appendix_chunk_ids(rows) == {"c2", "c3", "c4", "c5"}


@pytest.mark.parametrize(
    "headings",
    [
        ("Introduction", "A Simple Baseline", "A Second Baseline", "B Third", "Results"),
        ("1 Intro", "A. Data", "B. Model", "2 Results", "A. Setup", "B. Findings"),
        ("A Details", "B More"),  # nothing came before it
    ],
)
def test_letters_that_do_not_run_in_order_after_the_main_sections_are_not_an_appendix(
    headings: tuple[str, ...],
) -> None:
    assert appendix_chunk_ids(outline(*headings)) == set()


def test_letters_alone_with_no_b_are_not_a_run() -> None:
    assert appendix_chunk_ids(outline("Intro", "A Details", "A Details", "Results")) == set()


def test_one_heading_over_many_passages_counts_once_in_a_run() -> None:
    rows = outline("1 Intro", "A. DATA", "A. DATA", "A. DATA", "A.1. Sub", "B. More", "C. Stats")
    assert appendix_chunk_ids(rows) == {"c1", "c2", "c3", "c4", "c5", "c6"}


# ── the 30 demo papers' real headings ───────────────────────────────────────────────────────
DEMO = json.loads((Path(__file__).parent / "data" / "demo_outlines.json").read_text())


def demo_rows(paper: dict[str, Any]) -> list[tuple[str, int, str | None]]:
    rows: list[tuple[str, int, str | None]] = []
    for section, count in paper["runs"]:
        rows += [(str(len(rows) + i), len(rows) + i, section) for i in range(count)]
    return rows


def test_there_are_thirty_demo_papers_with_their_real_headings() -> None:
    assert len(DEMO) == 30 and sum(sum(n for _s, n in p["runs"]) for p in DEMO) == 2052


@pytest.mark.parametrize("paper", DEMO, ids=[p["title"][:30] for p in DEMO])
def test_each_demo_paper_has_the_appendix_it_has(paper: dict[str, Any]) -> None:
    # RAGBench numbers its appendix "7.1 ..." after the references: not found, by design (it
    # looks like a main section), so its count is 0 and the method simply has no appendix to avoid.
    assert len(appendix_chunk_ids(demo_rows(paper), paper["title"])) == paper["appendix"]


@pytest.mark.parametrize("paper", DEMO, ids=[p["title"][:30] for p in DEMO])
def test_no_numbered_main_section_of_a_demo_paper_is_ever_an_appendix(
    paper: dict[str, Any],
) -> None:
    rows = demo_rows(paper)
    inside = appendix_chunk_ids(rows, paper["title"])
    main = re.compile(r"^\d+(?:\.\d+)*\.?\s+[A-Za-z]")
    for chunk_id, _ordinal, heading in rows:
        if chunk_id in inside and heading and main.match(heading):
            raise AssertionError(f"{heading!r} is a numbered heading but counts as appendix")


def test_the_demo_papers_with_roman_or_lettered_subsections_lose_nothing() -> None:
    # TRAPPIST-1 c and High Tide letter their appendices "A.", "B."; the rest of each paper is main.
    for title, expected in (("Potential Atmospheric", 11), ("High Tide", 25)):
        paper = next(p for p in DEMO if p["title"].startswith(title))
        assert paper["appendix"] == expected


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


def test_roman_main_headings_without_a_full_stop_and_lettered_subsections_are_not_an_appendix() -> (
    None
):
    rows = outline(
        "I Introduction", "II Method", "A Data", "B Model", "III Results", "IV Conclusion"
    )
    assert appendix_chunk_ids(rows) == set()


def test_lettered_subsections_followed_by_numbered_main_sections_are_not_an_appendix() -> None:
    rows = outline("1 Intro", "A. Data", "B. Model", "2 Results", "3 Conclusion")
    assert appendix_chunk_ids(rows) == set()


def test_an_appendix_heading_earlier_makes_a_later_single_letter_an_appendix_letter() -> None:
    rows = outline("Intro", "Appendix", "1 Back to the main text", "A Simple Baseline")
    assert appendix_chunk_ids(rows) == {"c1", "c3"}

"""The lead listing's pure parts (slice 3.1): the lead choice, the appendix count, the markdown."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from card_leads_listing import appendix_headings, lead_of, render_listing  # noqa: E402

PROSE = (
    "We study whether small models can judge answers. The judge reads the question and the "
    "answer, and it returns a score. We test it on three public sets, and we find that it "
    "agrees with people about as often as people agree with each other."
)


def row(n: int, text: str, section: str | None = None, ref: bool = False) -> dict[str, object]:
    return {
        "id": f"c{n}",
        "ordinal": n,
        "section": section,
        "text": text,
        "page_start": 1,
        "is_reference": ref,
    }


def test_the_lead_is_the_abstract_and_the_author_list_is_passed_over() -> None:
    chunks = [row(0, "Ann Lee MIT a@mit.edu"), row(1, PROSE, "Abstract"), row(2, PROSE)]
    lead = lead_of(chunks)
    assert lead is not None and lead["id"] == "c1"


def test_no_prose_in_the_first_dozen_means_no_lead() -> None:
    assert lead_of([row(0, "Ann Lee MIT a@mit.edu")]) is None
    late = [row(n, "Ann Lee") for n in range(12)] + [row(12, PROSE)]
    assert lead_of(late) is None  # the card looks only at a paper's first twelve passages


def test_appendix_passages_are_counted_by_heading_with_each_start_listed_once() -> None:
    chunks = [
        row(0, "x", "1 Intro"),
        row(1, "x", "Appendix"),
        row(2, "x", "A.1 Prompts"),
        row(3, "x", "A.1 Prompts"),
        row(4, "x", None),
    ]
    assert appendix_headings(chunks, "T") == (4, ["Appendix", "A.1 Prompts"])
    assert appendix_headings(chunks[:1], "T") == (0, [])


def test_the_listing_shows_each_paper_its_lead_and_its_appendix() -> None:
    text = render_listing(
        [
            {
                "topic": "Topic",
                "title": "Paper One",
                "lead": row(1, PROSE, "Abstract"),
                "appendix": (3, ["A.1 Prompts"]),
            },
            {"topic": "Topic", "title": "Paper Two", "lead": None, "appendix": (0, [])},
        ]
    )
    assert "## Topic: Paper One" in text and "passage 1, section 'Abstract', page 1" in text
    assert "> We study whether small models" in text
    assert "Appendix passages: 3 (headings: A.1 Prompts)" in text
    assert "Lead: **none**" in text and "Appendix passages: 0\n" in text


def test_a_long_lead_is_cut_with_an_ellipsis() -> None:
    long = " ".join(["word"] * 200)
    text = render_listing([{"topic": "T", "title": "P", "lead": row(0, long), "appendix": (0, [])}])
    assert "…" in text

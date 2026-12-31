"""Stated gaps (exact quote, a real gap, a plain label) and ideas (two papers, no absence)."""

from __future__ import annotations

import pytest

from litlens_core.gaps import (
    IDEAS,
    MAX_GAPS_PER_PAPER,
    PHRASES,
    STATED_GAPS,
    Idea,
    QuoteRef,
    StatedGap,
    check_ideas,
    check_stated_gaps,
    claims_absence,
    gap_chunk_ids,
    is_discussion_heading,
)

PASSAGE = (
    "A limitation of this study is that we tested the method on English text only. The "
    "sample had 40 participants. In future work we plan to test other languages. "
    "The model reached 91 percent accuracy on the benchmark overall."
)
SOURCES = {1: PASSAGE}


def gap(quote: str, label: str = "Only English text was tested", source: int = 1) -> StatedGap:
    return StatedGap(quote=quote, source=source, label=label)


GOOD = "A limitation of this study is that we tested the method on English text only."


def test_an_exact_quote_that_states_a_limit_is_kept_with_its_label() -> None:
    result = check_stated_gaps([gap(GOOD)], SOURCES)
    assert [(g.quote, g.label, g.source) for g in result.kept] == [
        (GOOD, "Only English text was tested", 1)
    ]
    assert result.removed == ()


def test_a_sentence_that_only_reports_a_result_is_not_a_gap() -> None:
    quote = "The model reached 91 percent accuracy on the benchmark overall."
    assert check_stated_gaps([gap(quote)], SOURCES).removed == ("reports_a_result",)


def test_the_quote_must_be_in_the_passage_it_names() -> None:
    assert check_stated_gaps(
        [gap("A limitation of this study is that we tested the method on Dutch text only.")],
        SOURCES,
    ).removed == ("quote_not_found",)
    assert check_stated_gaps([gap(GOOD, source=7)], SOURCES).removed == ("unknown_source",)


def test_quote_size_and_quotation_marks_are_checked() -> None:
    assert check_stated_gaps([gap("English text only.")], SOURCES).removed == ("quote_size",)
    assert check_stated_gaps([gap("word " * 41)], SOURCES).removed == ("quote_size",)
    assert check_stated_gaps(
        [gap('A limitation is that we tested "the method" on English text only.')], SOURCES
    ).removed == ("quote_has_quotes",)


def test_the_label_is_at_most_ten_words_and_makes_no_new_number_or_absence_claim() -> None:
    assert check_stated_gaps([gap(GOOD, "w " * 11)], SOURCES).removed == ("label_size",)
    assert check_stated_gaps([gap(GOOD, "")], SOURCES).removed == ("label_size",)
    assert check_stated_gaps([gap(GOOD, "w " * 10)], SOURCES).kept
    assert check_stated_gaps([gap(GOOD, "Tested on 5 languages")], SOURCES).removed == (
        "label_has_number",
    )
    assert check_stated_gaps([gap(GOOD, "No research on other languages")], SOURCES).removed == (
        "claims_absence",
    )


def test_a_quote_repeated_is_kept_once_and_five_at_most() -> None:
    assert check_stated_gaps([gap(GOOD), gap(GOOD.lower())], SOURCES).removed == ("repeat",)
    many = [
        gap(f"A limitation of this study is that case {name} was not studied here.")
        for name in ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"]
    ]
    text = " ".join(g.quote for g in many)
    assert len(check_stated_gaps(many, {1: text}).kept) == MAX_GAPS_PER_PAPER


def test_nothing_found_is_an_empty_result_not_an_error() -> None:
    result = check_stated_gaps([], SOURCES)
    assert result.kept == () and result.removed == ()


# ── headings ────────────────────────────────────────────────────────────────────────────────
def test_passages_under_limit_future_and_closing_headings_come_first_in_order() -> None:
    outline = [
        ("c1", 1, "Introduction"),
        ("c2", 2, "Discussion"),
        ("c3", 3, "Limitations"),
        ("c4", 4, "Future Work"),
        ("c5", 5, "Conclusion"),
        ("c6", 6, "Conclusion"),
        ("c7", 7, "Conclusion"),
    ]
    assert gap_chunk_ids(outline) == ["c3", "c4", "c6", "c7"]
    assert gap_chunk_ids([("a", 1, None), ("b", 2, "Methods")]) == []
    assert is_discussion_heading("5 Discussion and Conclusions") and not is_discussion_heading(None)


def test_the_fixed_phrases_and_prompts_are_registered() -> None:
    assert (
        len(PHRASES) == 2 and STATED_GAPS.stamp == "stated-gaps@1" and IDEAS.stamp == "gap-ideas@1"
    )


# ── ideas ───────────────────────────────────────────────────────────────────────────────────
QUOTES = {
    1: QuoteRef("p1", "We tested the method on English text only."),
    2: QuoteRef("p2", "Only 40 participants took part in the study."),
    3: QuoteRef("p1", "Raters were not trained."),
}


def idea(
    text: str = "Test the method on other languages with a larger sample.",
    why: str = "One paper tested English only and another used few people.",
    quotes: list[int] | None = None,
) -> Idea:
    return Idea(idea=text, why=why, quotes=[1, 2] if quotes is None else quotes)


def test_an_idea_resting_on_two_papers_is_kept() -> None:
    result = check_ideas([idea()], QUOTES)
    assert result.kept[0].quotes == (1, 2) and result.removed == ()


def test_two_quotes_from_one_paper_are_not_two_papers() -> None:
    assert check_ideas([idea(quotes=[1, 3])], QUOTES).removed == ("one_paper",)
    assert check_ideas([idea(quotes=[1, 1])], QUOTES).removed == ("one_paper",)


def test_unknown_quotes_missing_quotes_and_empty_text_are_refused() -> None:
    assert check_ideas([idea(quotes=[1, 9])], QUOTES).removed == ("unknown_quote",)
    assert check_ideas([idea(quotes=[])], QUOTES).removed == ("no_quotes",)
    assert check_ideas([idea(text=" ")], QUOTES).removed == ("empty",)
    assert check_ideas([idea(text="x " * 200)], QUOTES).removed == ("too_long",)


def test_an_idea_may_not_have_quotation_marks_or_a_number_the_quotes_lack() -> None:
    assert check_ideas([idea(why='They said "English only".')], QUOTES).removed == (
        "has_quotation_marks",
    )
    assert check_ideas([idea(text="Use 500 participants.")], QUOTES).removed == (
        "number_not_in_quotes",
    )
    assert check_ideas([idea(text="Use more than 40 participants.")], QUOTES).kept


@pytest.mark.parametrize(
    "text",
    [
        "Nobody has studied this in other languages.",
        "No research exists on this.",
        "This remains unexplored.",
        "This has never been studied.",
        "It has not been explored in Dutch.",
        "A first study of other languages.",
        "There is a gap in the literature.",
        "No studies have looked at it.",
        "Other languages are understudied.",
        "The literature lacks this.",
    ],
)
def test_ideas_never_say_that_nobody_has_studied_something(text: str) -> None:
    assert claims_absence(text)
    assert check_ideas([idea(why=text)], QUOTES).removed == ("claims_absence",)


@pytest.mark.parametrize(
    "text",
    ["Extend it to other languages.", "Two papers leave this open.", "Combine the two designs."],
)
def test_ordinary_wording_is_not_an_absence_claim(text: str) -> None:
    assert not claims_absence(text)


def test_at_most_five_ideas_are_kept() -> None:
    names = ["alpha", "beta", "gamma", "delta", "epsilon", "zeta", "eta", "theta"]
    many = [idea(text=f"Direction {name} to try.") for name in names]
    assert len(check_ideas(many, QUOTES).kept) == 5

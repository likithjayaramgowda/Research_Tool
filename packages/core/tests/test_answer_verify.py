"""The deterministic answer checks (R5). Each rule has a test that fails if the rule is dropped."""

from __future__ import annotations

import pytest

from litlens_core.answer import (
    check_sentence,
    decide,
    quote_in,
    split_sentences,
    verify,
)

SOURCES = {
    1: "Bedtimes that varied by more than ninety minutes went with 31% more attention errors.",
    2: "Drift in the clock marker was largest in workers who rotated shifts. Timed light reduced "
    "drift by about a third.",
    3: "Naps of twenty minutes helped alert-\nness on the night shift.",
}


# ── splitting ───────────────────────────────────────────────────────────────────────────────
def test_sentences_split_on_full_stops_and_keep_their_markers() -> None:
    text = "One thing happened [1]. Another thing followed [2][3]. A third [1]."
    assert split_sentences(text) == [
        "One thing happened [1].",
        "Another thing followed [2][3].",
        "A third [1].",
    ]


def test_a_marker_after_the_full_stop_belongs_to_the_sentence_before() -> None:
    assert split_sentences("Errors rose. [2] Then they fell. [1]") == [
        "Errors rose. [2]",
        "Then they fell. [1]",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Errors rose by 0.85 points [1].",  # a decimal point
        "Calloway et al. found more errors [1].",  # an abbreviation, lower case follows
        "See Fig. 3 for the drift [2].",
        "This held, i.e. for all shifts [2].",
    ],
)
def test_a_full_stop_inside_a_number_or_abbreviation_does_not_split(text: str) -> None:
    assert split_sentences(text) == [text]


def test_line_breaks_split_and_bullets_are_dropped() -> None:
    assert split_sentences("- First point [1].\n- Second point [2].\n\n3. Third [3].") == [
        "First point [1].",
        "Second point [2].",
        "Third [3].",
    ]


def test_a_question_mark_and_an_exclamation_end_sentences() -> None:
    assert split_sentences("Is it so? It is [1]! Yes [2].") == [
        "Is it so?",
        "It is [1]!",
        "Yes [2].",
    ]


def test_empty_text_has_no_sentences() -> None:
    assert split_sentences("  \n \n") == []


# ── a citation is required ──────────────────────────────────────────────────────────────────
def test_a_cited_sentence_passes_and_shows_no_markers() -> None:
    checked = check_sentence(1, "Errors rose by 31% [1].", SOURCES)
    assert (checked.ok, checked.kind, checked.citations) == (True, "claim", (1,))
    assert checked.text == "Errors rose by 31%."


def test_markers_before_the_full_stop_leave_no_gap() -> None:
    assert check_sentence(1, "Drift fell [2] [1].", SOURCES).text == "Drift fell."


def test_a_sentence_with_no_citation_fails() -> None:
    checked = check_sentence(1, "Errors rose by 31%.", SOURCES)
    assert (checked.ok, checked.problem) == (False, "no_citation")


def test_two_citations_in_one_marker_and_in_two_markers() -> None:
    assert check_sentence(1, "Both held [1, 2].", SOURCES).citations == (1, 2)
    assert check_sentence(1, "Both held [2][1][2].", SOURCES).citations == (2, 1)


# ── a cited number must have been sent ──────────────────────────────────────────────────────
@pytest.mark.parametrize("marker", ["[4]", "[0]", "[1][9]", "[2, 7]"])
def test_a_citation_to_a_source_that_was_not_sent_fails(marker: str) -> None:
    checked = check_sentence(1, f"Errors rose {marker}.", SOURCES)
    assert (checked.ok, checked.problem) == (False, "unknown_source")


def test_an_empty_source_list_makes_every_citation_unknown() -> None:
    assert check_sentence(1, "Errors rose [1].", {}).problem == "unknown_source"


# ── quotes must be in the cited passage ─────────────────────────────────────────────────────
def test_a_quote_that_is_in_the_cited_source_passes() -> None:
    sentence = 'They reported "31% more attention errors" [1].'
    assert check_sentence(1, sentence, SOURCES).ok


def test_a_quote_that_is_not_in_the_cited_source_fails() -> None:
    sentence = 'They reported "45% more attention errors" [1].'
    assert check_sentence(1, sentence, SOURCES).problem == "quote_not_found"


def test_a_quote_from_a_source_the_sentence_does_not_cite_fails() -> None:
    # The words exist, but in source 2, and the sentence cites only source 1.
    sentence = 'Light "reduced drift by about a third" [1].'
    assert check_sentence(1, sentence, SOURCES).problem == "quote_not_found"
    assert check_sentence(1, 'Light "reduced drift by about a third" [1][2].', SOURCES).ok


def test_a_quote_may_differ_in_case_spacing_and_curly_quotes() -> None:
    assert check_sentence(1, "They saw “MORE   attention errors” [1].", SOURCES).ok


def test_a_quote_may_cross_a_hyphenated_line_break_in_the_pdf() -> None:
    assert check_sentence(1, 'Naps improved "alertness" [3].', SOURCES).ok


def test_an_ellipsis_checks_each_piece_in_order() -> None:
    assert check_sentence(1, 'Drift was "largest ... rotated shifts" [2].', SOURCES).ok
    assert (
        check_sentence(1, 'Drift was "rotated shifts ... largest" [2].', SOURCES).problem
        == "quote_not_found"
    )


def test_an_unclosed_quotation_mark_fails() -> None:
    assert check_sentence(1, 'They said "more attention errors [1].', SOURCES).problem == (
        "unbalanced_quote"
    )


def test_an_empty_quote_does_not_pass() -> None:
    assert check_sentence(1, 'They said "" [1].', SOURCES).problem == "quote_not_found"


def test_quote_in_is_exact_about_words() -> None:
    assert quote_in("ninety minutes", SOURCES[1])
    assert not quote_in("ninety-five minutes", SOURCES[1])
    assert not quote_in("minutes ninety", SOURCES[1])


# ── "The sources do not ..." ────────────────────────────────────────────────────────────────
def test_a_plain_gap_note_needs_no_citation() -> None:
    checked = check_sentence(1, "The sources do not say how long the trial lasted.", SOURCES)
    assert (checked.ok, checked.kind) == (True, "gap_note")


@pytest.mark.parametrize(
    "text",
    [
        "The sources do not say, but sleep matters most.",
        "The sources do not say; sleep matters most.",
        "The sources do not say. " + "x" * 300,
        "Sleep matters most.",
        "The sources do not say why [9].",
        "The sources do not say why [see the appendix].",
    ],
)
def test_a_gap_note_cannot_carry_a_claim_behind_it(text: str) -> None:
    assert not check_sentence(1, text, SOURCES).ok


# ── the whole answer, and what is left of it ────────────────────────────────────────────────
def test_verify_reports_each_sentence_and_which_sources_were_used() -> None:
    answer = (
        "Errors rose by 31% [1]. Timed light reduced drift [2]. "
        "Napping is best, as everyone knows. The sources do not give a dose."
    )
    verification = verify(answer, SOURCES)
    assert [(s.index, s.problem) for s in verification.sentences] == [
        (1, None),
        (2, None),
        (3, "no_citation"),
        (4, None),
    ]
    assert [s.text for s in verification.removed] == ["Napping is best, as everyone knows."]
    assert verification.cited_numbers == (1, 2)
    assert decide(verification) == "answered"


def test_cited_numbers_ignore_sentences_that_failed() -> None:
    verification = verify("Errors rose [1]. Something odd [3] and invented [8].", SOURCES)
    assert verification.cited_numbers == (1,)


def test_losing_exactly_half_still_answers() -> None:
    verification = verify("Good one [1]. Good two [2]. Bad three. Bad four.", SOURCES)
    assert len(verification.removed) == 2
    assert decide(verification) == "answered"


def test_losing_more_than_half_is_a_refusal() -> None:
    verification = verify("Good one [1]. Bad two. Bad three. Bad four.", SOURCES)
    assert decide(verification) == "unverified"


def test_an_answer_with_only_a_gap_note_is_not_an_answer() -> None:
    assert decide(verify("The sources do not cover this.", SOURCES)) == "unverified"


def test_nothing_survives_is_a_refusal() -> None:
    assert decide(verify("No citations anywhere. None at all.", SOURCES)) == "unverified"


def test_an_empty_answer_is_a_refusal() -> None:
    assert decide(verify("", SOURCES)) == "unverified"

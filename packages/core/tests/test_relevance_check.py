"""The relevance checks: one verdict per paper, citations from that paper only, no overclaiming."""

from __future__ import annotations

import pytest

from litlens_core.relevance import (
    LABEL_WORDS,
    MAX_PAPERS,
    RELEVANCE,
    STORED,
    PaperPassages,
    PaperVerdict,
    RelevanceReply,
    check_relevance,
)

ONE = PaperPassages(
    1, {1: "We measure faithfulness of RAG answers with 12 raters.", 2: "Other text."}
)
TWO = PaperPassages(2, {3: "A study of city centres after remote work.", 4: "More on offices."})
PAPERS = [ONE, TWO]


def verdict(
    paper: int,
    label: str = "relevant",
    reason: str = "It measures faithfulness.",
    sources: list[int] | None = None,
) -> PaperVerdict:
    return PaperVerdict.model_validate(
        {
            "paper": paper,
            "label": label,
            "reason": reason,
            "sources": [1] if sources is None else sources,
        }
    )


def run(*verdicts: PaperVerdict, papers: list[PaperPassages] = PAPERS):
    return check_relevance(RelevanceReply(verdicts=list(verdicts)), papers)


def test_a_good_verdict_for_each_paper_is_kept_in_the_order_of_the_papers() -> None:
    first, second = run(verdict(2, "partly", "It is about offices.", [3]), verdict(1))
    assert (first.number, second.number) == (1, 2)
    assert first.verdict is not None and first.verdict.label == "relevant"
    assert first.verdict.sources == (1,)
    assert second.verdict is not None and second.verdict.label == "partly"


def test_a_paper_without_a_verdict_is_missing_and_one_with_two_is_a_duplicate() -> None:
    first, second = run(verdict(1), verdict(1))
    assert first.problem == "duplicate" and first.verdict is None
    assert second.problem == "missing"


def test_a_citation_to_another_papers_passage_is_wrong_paper_not_unknown() -> None:
    (one, _two) = run(verdict(1, sources=[3]), verdict(2, sources=[3]))
    assert one.problem == "wrong_paper"
    assert _two.verdict is not None  # the other paper's own citation is fine


def test_a_mix_of_own_and_foreign_passages_is_still_wrong_paper() -> None:
    (one, _) = run(verdict(1, sources=[1, 4]), verdict(2, sources=[3]))
    assert one.problem == "wrong_paper"


def test_a_passage_that_was_never_sent_is_unknown_source() -> None:
    (one, _) = run(verdict(1, sources=[99]), verdict(2, sources=[3]))
    assert one.problem == "unknown_source"


def test_no_citation_and_empty_and_long_reasons_are_refused() -> None:
    assert run(verdict(1, sources=[]), verdict(2, sources=[3]))[0].problem == "no_citation"
    assert run(verdict(1, reason="   "), verdict(2, sources=[3]))[0].problem == "empty_reason"
    assert run(verdict(1, reason="word " * 100), verdict(2, sources=[3]))[0].problem == "too_long"


def test_a_quote_must_be_in_the_cited_passage_and_a_number_too() -> None:
    bad_quote = verdict(1, reason='It says "a thing the passage never wrote".')
    assert run(bad_quote, verdict(2, sources=[3]))[0].problem == "quote_not_found"
    good_quote = verdict(1, reason='It measures "faithfulness of RAG answers".')
    assert run(good_quote, verdict(2, sources=[3]))[0].verdict is not None
    assert run(verdict(1, reason="It used 12 raters."), verdict(2, sources=[3]))[0].verdict
    wrong_number = verdict(1, reason="It used 99 raters.")
    assert run(wrong_number, verdict(2, sources=[3]))[0].problem == "number_not_in_source"


@pytest.mark.parametrize(
    "reason",
    [
        "The paper does not discuss the topic.",
        "This study has no link to it.",
        "The whole paper is about something else.",
        "It is unrelated to the topic.",
        "Irrelevant to what you study.",
        "There is nothing in the paper about it.",
        "The paper is not about remote work.",
    ],
)
def test_a_not_relevant_reason_may_not_speak_for_the_whole_paper(reason: str) -> None:
    (one, _) = run(verdict(1, "not_relevant", reason), verdict(2, sources=[3]))
    assert one.problem == "overclaim" and one.verdict is None


def test_a_not_relevant_reason_about_the_passages_is_kept() -> None:
    reason = "The passages read are about rater counts and do not show a link to the topic."
    (one, _) = run(verdict(1, "not_relevant", reason), verdict(2, sources=[3]))
    assert one.verdict is not None and one.verdict.label == "not_relevant"


def test_the_overclaim_rule_applies_only_to_not_relevant() -> None:
    reason = "This paper does not stop at one metric."
    (one, _) = run(verdict(1, "partly", reason), verdict(2, sources=[3]))
    assert one.verdict is not None


def test_markers_in_the_reason_are_taken_out_and_the_cited_numbers_kept_once() -> None:
    (one, _) = run(
        verdict(1, reason="It measures faithfulness [1].", sources=[1, 1, 2]),
        verdict(2, sources=[3]),
    )
    assert one.verdict is not None
    assert "[" not in one.verdict.reason and one.verdict.sources == (1, 2)


def test_the_labels_are_words_and_the_table_spelling_is_kept() -> None:
    assert LABEL_WORDS == {
        "relevant": "Relevant",
        "partly": "Partly",
        "not_relevant": "Not relevant",
    }
    assert STORED["not_relevant"] == "not-relevant" and MAX_PAPERS == 4
    assert RELEVANCE.stamp == "relevance@1"

"""The second reader of a card (slice 3.1, round 3): the question it is asked, how its answer is
read, and what taking a sentence out does to a card. All pure: no model is asked here."""

from __future__ import annotations

import json
from pathlib import Path

from litlens_core.cards import (
    FIELDS,
    LEFT_OUT,
    NOT_FOUND,
    SUPPORT,
    CardFields,
    SupportItem,
    SupportReply,
    SupportVerdict,
    check_card,
    decide,
    doubts,
    items_of,
    one_line,
    render_items,
    sentence_id,
    take_out,
    too_big,
)
from litlens_core.llm.prompts import get

SOURCES = {
    1: "ARES trains judges on synthetic data. It uses 150 annotations.",
    2: "The prototype reached 93 percent agreement on one dataset.",
}


def card(**fields: list[tuple[str, list[int]]]) -> CardFields:
    return CardFields.model_validate(
        {
            name: [{"text": t, "sources": s} for t, s in fields[name]] if name in fields else None
            for name in FIELDS
        }
    )


def checked():
    return check_card(
        card(
            method=[("ARES trains judges on synthetic data.", [1])],
            findings=[
                ("It reached 93 percent agreement.", [2]),
                ("It uses 150 annotations.", [1, 2]),
            ],
        ),
        SOURCES,
    )


def test_the_prompt_is_registered_and_says_what_not_supported_means() -> None:
    assert SUPPORT.stamp == "card-support@1" and get("card-support@1") is SUPPORT
    for must in (
        "NOT supported",
        "wrong thing",
        "more general",
        "contradicts",
        "every all, both, every, always or never",
        "read the cells",
        "If you are unsure, answer not supported",
    ):
        assert must in SUPPORT.system


def test_sentence_ids_match_the_ones_a_card_shows() -> None:
    assert sentence_id("findings", 2) == "findings2"


def test_items_carry_only_the_passages_the_sentence_cites_in_order() -> None:
    items = items_of(checked(), SOURCES)
    assert [i.id for i in items] == ["method1", "findings1", "findings2"]
    assert items[0].passages == ((1, SOURCES[1]),)
    assert items[2].passages == ((1, SOURCES[1]), (2, SOURCES[2]))


def test_the_question_lists_each_sentence_with_its_passages() -> None:
    text = render_items(items_of(checked(), SOURCES))
    assert text.count("Sentence ") == 3
    assert (
        "Sentence findings1: It reached 93 percent agreement.\nPassages it cites:\n[2] The" in text
    )
    # Findings 1 cites only passage 2, so passage 1's text is not in its block.
    first = text.split("Sentence findings2")[0].split("Sentence findings1")[1]
    assert "ARES trains" not in first


def reply(*pairs: tuple[str, bool]) -> SupportReply:
    return SupportReply(
        verdicts=[SupportVerdict(id=i, supported=ok, reason="r") for i, ok in pairs]
    )


def test_a_sentence_the_model_did_not_mention_is_not_supported() -> None:
    items = items_of(checked(), SOURCES)
    got = decide(items, reply(("method1", True), ("findings1", True)))
    assert got["method1"][0] and got["findings1"][0]
    assert got["findings2"] == (False, "the checking model gave no verdict")


def test_a_sentence_answered_twice_differently_is_not_supported() -> None:
    items = [SupportItem("method1", "t", ())]
    got = decide(items, reply(("method1", True), ("method1", False)))
    assert got["method1"] == (False, "answered twice, differently")
    assert decide(items, reply(("method1", True), ("method1", True)))["method1"][0]


def test_an_id_that_was_not_asked_about_is_ignored() -> None:
    items = [SupportItem("method1", "t", ())]
    assert list(decide(items, reply(("made_up9", True)))) == ["method1"]


def test_taking_a_sentence_out_keeps_the_rest_and_says_why() -> None:
    before = checked()
    items = items_of(before, SOURCES)
    verdicts = decide(items, reply(("method1", True), ("findings1", True), ("findings2", False)))
    after, taken = take_out(before, verdicts)
    assert [s.text for s in after.fields["findings"]] == ["It reached 93 percent agreement."]
    assert [t.id for t in taken] == ["findings2"] and taken[0].reason == "r"
    assert after.left_out == ()  # findings still has a sentence


def test_a_field_emptied_by_the_second_reader_is_left_out() -> None:
    before = checked()
    verdicts = decide(items_of(before, SOURCES), reply(("method1", False)))
    after, taken = take_out(before, verdicts)
    assert "method" in after.left_out and after.fields["method"] == ()
    assert {t.id for t in taken} == {"method1", "findings1", "findings2"}
    assert after.left_out == ("method", "findings")


def test_a_field_the_model_left_empty_is_not_left_out() -> None:
    before = checked()
    assert before.left_out == ()  # question, data, limitations were null: "not found"
    after, _ = take_out(before, decide(items_of(before, SOURCES), reply()))
    assert "question" not in after.left_out and "limitations" not in after.left_out


def test_a_field_the_code_checks_emptied_is_left_out_before_the_second_reader() -> None:
    done = check_card(card(data=[("It has 999 rows.", [1])]), SOURCES)  # 999 is in no passage
    assert done.fields["data"] == () and done.left_out == ("data",)


def test_the_two_phrases_differ() -> None:
    assert NOT_FOUND != LEFT_OUT and LEFT_OUT.startswith("Left out:")


def test_taking_out_the_same_field_twice_lists_it_once() -> None:
    done = check_card(card(data=[("It has 999 rows.", [1])]), SOURCES)
    after, _ = take_out(done, {})
    assert after.left_out == ("data",)


# ── the second reader as a warning (round 4) ───────────────────────────────────────────────
RECORDED = json.loads((Path(__file__).parent / "data" / "qwen_support_ragbench.json").read_text())


def recorded_reply() -> SupportReply:
    """A real reply from qwen3.8-27b to the RAGBench card@3 draft (recorded 2026-12-30)."""
    return SupportReply.model_validate({"verdicts": RECORDED["verdicts"]})


def recorded_items() -> list[SupportItem]:
    return [SupportItem(v["id"], "s", ((1, "p"),)) for v in RECORDED["verdicts"]]


def test_one_line_is_the_first_sentence_and_short() -> None:
    assert one_line("The number is wrong. It belongs to the other table.") == "The number is wrong"
    assert one_line("  one\n  two   words. ") == "one two words"
    assert one_line("") == ""


def test_one_line_cuts_a_long_reason_at_a_word_with_an_ellipsis() -> None:
    long = "word " * 100
    cut = one_line(long, 40)
    assert cut.endswith("…") and len(cut) <= 40 and " …" not in cut
    assert one_line("x" * 200, 40) == "x" * 39 + "…"  # no space to cut at: cut anyway


def test_doubts_names_each_sentence_not_supported_with_a_short_reason() -> None:
    notes, whole = doubts(recorded_items(), recorded_reply())
    assert set(notes) == {"method1", "data1"}  # what qwen really doubted in that draft
    assert whole is True
    assert all(0 < len(n) <= 140 for n in notes.values())
    assert "twelve component datasets" in notes["data1"] or "twelve" in notes["method1"]


def test_a_sentence_the_model_skipped_has_no_note_and_the_card_is_not_whole() -> None:
    items = [SupportItem("a1", "s", ((1, "p"),)), SupportItem("b1", "s", ((1, "p"),))]
    reply = SupportReply(verdicts=[SupportVerdict(id="a1", supported=False, reason="No.")])
    notes, whole = doubts(items, reply)
    assert notes == {"a1": "No"} and whole is False


def test_an_answer_that_contradicts_itself_is_a_doubt() -> None:
    items = [SupportItem("a1", "s", ((1, "p"),))]
    reply = SupportReply(
        verdicts=[
            SupportVerdict(id="a1", supported=True, reason="ok"),
            SupportVerdict(id="a1", supported=False, reason="not ok"),
        ]
    )
    assert doubts(items, reply)[0] == {"a1": "answered twice, differently"}


def test_an_empty_reason_still_gives_a_note() -> None:
    items = [SupportItem("a1", "s", ((1, "p"),))]
    reply = SupportReply(verdicts=[SupportVerdict(id="a1", supported=False, reason=" ")])
    assert doubts(items, reply)[0]["a1"].startswith("The second check doubted")


def test_an_id_nobody_asked_about_is_ignored_by_doubts() -> None:
    items = [SupportItem("a1", "s", ((1, "p"),))]
    reply = SupportReply(
        verdicts=[
            SupportVerdict(id="a1", supported=True, reason="ok"),
            SupportVerdict(id="zz9", supported=False, reason="stray"),
        ]
    )
    assert doubts(items, reply) == ({}, True)


def test_too_big_counts_sentences_and_passages_against_one_call() -> None:
    small = [SupportItem("a1", "x" * 100, ((1, "y" * 100),))]
    assert too_big(small) is False
    edge = [SupportItem("a1", "x", ((1, "y" * 15_999),))]  # exactly the cap
    assert too_big(edge) is False
    assert too_big([SupportItem("a1", "x", ((1, "y" * 16_000),))]) is True
    assert (
        too_big(
            [
                SupportItem("a1", "x", ((1, "y" * 8_000), (2, "z" * 8_000))),
            ]
        )
        is True
    )

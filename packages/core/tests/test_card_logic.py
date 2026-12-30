"""Paper cards: the schema, the prompt, the checks, and the stored phrase vectors (slice 3.1)."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from litlens_core.cards import (
    CARD,
    CARD_V2,
    FIELDS,
    CardFields,
    CardSentence,
    check_card,
    number_in,
    numbers_in,
)
from litlens_core.cards import phrases as phrase_module
from litlens_core.cards import vectors as vector_module
from litlens_core.cards.check import has_real_quote, number_problem
from litlens_core.cards.prompt import CARD_V1
from litlens_core.llm.prompts import get

REPO = Path(__file__).resolve().parents[3]


def card(**fields: list[tuple[str, list[int]]] | None) -> CardFields:
    return CardFields.model_validate(
        {
            name: None
            if fields.get(name) is None
            else [{"text": t, "sources": s} for t, s in fields[name] or []]
            for name in FIELDS
        }
    )


SOURCES = {
    1: "We evaluate on 1,000 questions from three benchmarks, with 85.5% accuracy in 2023.",
    2: 'The authors state: "our sample is small" and list it as a limitation.',
    3: "GPT-4 scored 72 on the test.",
}


# ── the schema ──────────────────────────────────────────────────────────────────────────────
def test_the_five_fields_are_in_the_order_they_are_shown() -> None:
    assert FIELDS == ("question", "method", "data", "findings", "limitations")


def test_a_field_may_be_null_or_a_list_of_cited_sentences() -> None:
    parsed = card(question=[("Why?", [1])], method=None)
    assert parsed.sentences("question") == [CardSentence(text="Why?", sources=[1])]
    assert parsed.sentences("method") == []


def test_the_schema_refuses_extra_fields_and_missing_ones() -> None:
    with pytest.raises(ValidationError):
        CardFields.model_validate({name: None for name in FIELDS} | {"summary": []})
    with pytest.raises(ValidationError):
        CardFields.model_validate({"question": None})


def test_the_json_schema_is_strict_enough_for_the_provider() -> None:
    schema = CardFields.model_json_schema()
    assert schema["additionalProperties"] is False
    assert sorted(schema["required"]) == sorted(FIELDS)
    assert schema["$defs"]["CardSentence"]["additionalProperties"] is False


# ── the prompt ──────────────────────────────────────────────────────────────────────────────
def test_the_prompt_is_registered_as_card_three_and_names_the_rules() -> None:
    assert CARD.stamp == "card@3" and get("card@3") is CARD
    for must in ("ONLY", "null", "number you write", "future work", "robustness check"):
        assert must in CARD.system
    assert "MUST contain a short exact quote" in CARD.system
    for rule in (
        "Say who does what",
        "not the authors' method",
        "Keep the scope and the conditions",
    ):
        assert rule in CARD.system
    assert "one planet" in CARD.system and "never turn it into a general statement" in CARD.system
    # card@3's own rules: the number joined to the wrong thing, the part no passage states, the
    # comparison claimed for every measure, the main result first, the paper's own limitation.
    for rule in (
        "Never join a number or a name to a thing from another sentence",
        "leave that part out of the sentence",
        "says what it is against",
        "begin with the paper's main result",
        "only a limitation of this paper's own work",
    ):
        assert rule in CARD.system
    system, user = CARD.render(title="A Paper", sources="[1] text")
    assert system.role == "system" and "A Paper" in user.content and "[1] text" in user.content


def test_card_two_is_kept_exactly_as_it_made_the_cards_of_the_29th() -> None:
    old = get("card@2")
    assert old is CARD_V2 and old is not CARD
    assert "Keep the scope and the conditions" in old.system
    assert "Never join a number or a name" not in old.system
    # card@3 is card@2's rules plus more, never fewer.
    assert old.system.split("Rules:\n", 1)[1] in CARD.system


def test_card_one_is_kept_exactly_as_it_made_the_sample_cards() -> None:
    old = get("card@1")
    assert old is CARD_V1 and old is not CARD
    assert "limitations the authors themselves state" in old.system


# ── numbers ─────────────────────────────────────────────────────────────────────────────────
def test_numbers_are_read_as_written_without_thousands_separators() -> None:
    assert numbers_in("It uses 1,000 items and 85.5% of 2023 in GPT-4, 1,000 again.") == [
        "1000",
        "85.5",
        "2023",
        "4",
    ]
    assert numbers_in("No numbers here.") == []
    assert numbers_in("It ends with 5.") == ["5"]


@pytest.mark.parametrize(
    ("token", "passage", "found"),
    [
        ("85", "Score was 85.5 and", False),  # part of a longer number
        ("85.5", "Score was 85.5 and", True),
        ("1000", "n = 1,000.", True),
        ("5", "in 2015", False),
        ("5", "ran 5 times", True),
        ("5", "ran 5.", True),
        ("4", "GPT-4 scored", True),
        ("31", "31% more", True),
        ("3", "p = 0.3", False),
    ],
)
def test_a_number_must_be_a_whole_number_of_the_passage(
    token: str, passage: str, found: bool
) -> None:
    assert number_in(token, passage) is found


def test_number_problem_looks_only_at_the_cited_passages() -> None:
    assert number_problem("It had 72 runs.", [SOURCES[1], SOURCES[3]]) is False
    assert number_problem("It had 72 runs.", [SOURCES[1]]) is True
    assert number_problem("No figures at all.", [SOURCES[1]]) is False


# ── the checks ──────────────────────────────────────────────────────────────────────────────
def test_a_sentence_that_passes_every_check_is_kept_with_its_sources() -> None:
    checked = check_card(
        card(
            data=[("It uses 1000 questions.", [1]), ("GPT-4 scored 72.", [3, 1])],
            limitations=[('The authors say "our sample is small".', [2])],
        ),
        SOURCES,
    )
    assert [(s.text, s.sources) for s in checked.fields["data"]] == [
        ("It uses 1000 questions.", (1,)),
        ("GPT-4 scored 72.", (3, 1)),
    ]
    assert checked.fields["limitations"][0].sources == (2,)
    assert checked.removed == () and not checked.empty


@pytest.mark.parametrize(
    ("sentence", "sources", "problem"),
    [
        ("Uncited.", [], "no_citation"),
        ("Cites the unseen.", [9], "unknown_source"),
        ("Says 47% happened.", [1], "number_not_in_source"),
        ("It scored 72.", [1], "number_not_in_source"),  # 72 is in passage 3, not passage 1
        ('Says "nothing of the kind".', [2], "quote_not_found"),
        ('Says "unbalanced.', [2], "unbalanced_quote"),
    ],
)
def test_each_check_removes_the_sentence_and_says_why(
    sentence: str, sources: list[int], problem: str
) -> None:
    checked = check_card(card(findings=[(sentence, sources)]), SOURCES)
    assert checked.fields["findings"] == () and checked.removed == (problem,)
    assert checked.empty


def test_markers_inside_the_text_are_not_numbers_to_check() -> None:
    checked = check_card(card(findings=[("It scored 72 [3].", [3])]), SOURCES)
    assert [s.text for s in checked.fields["findings"]] == ["It scored 72."]


def test_a_field_with_nothing_left_is_empty_and_the_others_stay() -> None:
    checked = check_card(
        card(method=[("Uncited.", [])], data=[("It uses 1000 questions.", [1])]), SOURCES
    )
    assert checked.fields["method"] == () and len(checked.fields["data"]) == 1
    assert not checked.empty


def test_an_all_empty_card_is_empty() -> None:
    assert check_card(card(), SOURCES).empty


def test_a_sentence_made_only_of_markers_is_removed() -> None:
    checked = check_card(card(findings=[("[1]", [1])]), SOURCES)
    assert checked.empty and checked.removed == ("no_citation",)


# ── the phrases and their vectors ───────────────────────────────────────────────────────────
def test_the_stored_vectors_belong_to_the_phrases_as_they_are_now() -> None:
    """If this fails a phrase was edited: run scripts/embed_card_phrases.py again."""
    assert phrase_module.digest() == vector_module.DIGEST


def test_the_digest_changes_with_any_phrase() -> None:
    changed = dict(phrase_module.PHRASES)
    changed["data"] = "something else"
    assert phrase_module.digest(changed) != phrase_module.digest()


def test_there_is_one_phrase_and_one_vector_per_field() -> None:
    assert list(phrase_module.PHRASES) == list(FIELDS)
    assert list(vector_module.VECTORS) == list(FIELDS)


def test_the_vectors_come_from_the_model_the_embedder_runs() -> None:
    source = (REPO / "supabase/functions/embed/index.ts").read_text()
    model = re.search(r'const MODEL = "([^"]+)"', source)
    assert model is not None and model.group(1) == vector_module.MODEL


@pytest.mark.parametrize("name", FIELDS)
def test_each_vector_is_a_384_dimension_unit_vector(name: str) -> None:
    vector = vector_module.VECTORS[name]
    assert len(vector) == 384
    assert math.isclose(math.sqrt(sum(v * v for v in vector)), 1.0, abs_tol=0.01)


def test_the_vectors_are_different_from_each_other() -> None:
    values = [tuple(v) for v in vector_module.VECTORS.values()]
    assert len(set(values)) == len(FIELDS)


def test_the_models_answer_round_trips_through_the_schema() -> None:
    text = json.dumps({name: None for name in FIELDS})
    assert CardFields.model_validate_json(text).sentences("data") == []


# ── a limitation must carry an exact quote ──────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ('The authors admit "our sample is small".', True),
        ("The authors admit their sample is small.", False),
        ('The authors call it "small".', False),  # one word is not a quote a reader can judge
        ('The sample is "very small" only.', False),  # two words
        ("The sample is \u201cquite small indeed\u201d.", True),
    ],
)
def test_a_real_quote_is_three_words_or_more_in_quotation_marks(
    sentence: str, expected: bool
) -> None:
    assert has_real_quote(sentence) is expected


def test_a_limitation_without_a_quote_is_removed_but_the_same_words_as_a_finding_stay() -> None:
    sentence = ("The authors say the sample is small.", [2])
    checked = check_card(card(limitations=[sentence], findings=[sentence]), SOURCES)
    assert checked.fields["limitations"] == () and checked.removed == ("limitation_without_quote",)
    assert len(checked.fields["findings"]) == 1


def test_a_limitation_quote_must_still_be_in_the_passage_it_cites() -> None:
    checked = check_card(
        card(limitations=[('They admit "the sample was tiny indeed".', [2])]), SOURCES
    )
    assert checked.removed == ("quote_not_found",)

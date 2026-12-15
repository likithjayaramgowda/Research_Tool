"""The judge's layout, and what its verdicts are allowed to count."""

from typing import Any, cast

import pytest

import judge
import runner
from litlens_core.llm import LLMClient
from litlens_core.llm.types import LLMResult, Usage

SENTENCES = [{"text": "One.", "cites": [2]}, {"text": "Two.", "cites": [1, 10]}]


def verdict(sentence: int, found: str, passages: list[int]) -> judge.SentenceVerdict:
    return judge.SentenceVerdict.model_validate(
        {"sentence": sentence, "verdict": found, "supporting_passages": passages}
    )


def test_render_orders_passages_by_number_not_by_text() -> None:
    passages, sentences = judge.render(SENTENCES, {"10": "ten", "2": "two", "1": "one"})
    assert passages == "[1]\none\n\n[2]\ntwo\n\n[10]\nten"
    assert sentences == "1. (cites [2]) One.\n2. (cites [1], [10]) Two."


def test_a_passage_the_sentence_did_not_cite_never_counts() -> None:
    found = judge.Support(
        sentences=[verdict(2, "partly", [10, 10, 2]), verdict(1, "supported", [2, 1])]
    )
    assert judge.verdicts(found, SENTENCES) == [
        {"verdict": "supported", "supporting": [2]},
        {"verdict": "partly", "supporting": [10]},
    ]


@pytest.mark.parametrize("numbers", [[1], [1, 3], [1, 2, 3]])
def test_a_judge_that_skips_or_invents_a_sentence_is_an_error(numbers: list[int]) -> None:
    found = judge.Support(sentences=[verdict(n, "supported", []) for n in numbers])
    with pytest.raises(judge.JudgeError):
        judge.verdicts(found, SENTENCES)


class Fake:
    models = ["judge-model"]

    def __init__(self, output: Any) -> None:
        self.output = output
        self.asked: list[tuple[str, dict[str, str]]] = []

    def structured(self, prompt: Any, schema: Any, **variables: str) -> LLMResult[Any]:
        self.asked.append((prompt.stamp, variables))
        return LLMResult(self.output, "judge-model", prompt.stamp, Usage(500, 100))


def run(item: dict[str, Any], fake: Fake, pace: runner.Pacer) -> dict[str, Any]:
    return judge.judge(item, cast(LLMClient, fake), pace)


def test_an_answer_is_judged_sentence_by_sentence() -> None:
    fake = Fake(judge.Support(sentences=[verdict(1, "unsupported", [])]))
    pace = runner.Pacer(lambda: 0.0, lambda _: None, a_minute=600)
    item = {
        "status": "answered",
        "sentences": SENTENCES[:1],
        "passages": {"2": "two"},
        "not_covered": None,
    }
    judged = run(item, fake, pace)
    assert judged["verdicts"] == [{"verdict": "unsupported", "supporting": []}]
    assert judged["judge"] == {"model": "judge-model", "prompt_version": judge.SUPPORT.stamp}
    assert pace.ready["judge-model"] == 60.0
    assert pace.used == {"judge-model": 600}


def test_a_refusals_note_is_checked_for_answering_anyway() -> None:
    fake = Fake(judge.Note(answers_question=True))
    item = {"status": "no_evidence", "question": "Why?", "not_covered": "It is because of x."}
    pace = runner.Pacer(lambda: 0.0, lambda _: None)
    judged = run(item, fake, pace)
    assert pace.used == {"judge-model": 600}  # the judge's tokens count against its quota
    assert judged["note_answers"] is True
    assert fake.asked == [(judge.NOTE.stamp, {"question": "Why?", "note": "It is because of x."})]


def test_a_refusal_without_a_note_needs_no_judge() -> None:
    fake = Fake(None)
    item = {"status": "no_evidence", "not_covered": None}
    assert run(item, fake, runner.Pacer()) == item
    assert fake.asked == []


class TwoReplies(Fake):
    def structured(self, prompt: Any, schema: Any, **variables: str) -> LLMResult[Any]:
        self.output = (
            judge.Premise(corrects_premise=True)
            if schema is judge.Premise
            else judge.Support(sentences=[verdict(1, "supported", [2])])
        )
        return super().structured(prompt, schema, **variables)


def test_a_false_premise_answer_is_also_asked_whether_it_corrects_the_premise() -> None:
    fake = TwoReplies(None)
    item = {
        "status": "answered",
        "question": "Why does it need labels?",
        "sentences": SENTENCES[:1],
        "passages": {"2": "two"},
        "not_covered": None,
    }
    pace = runner.Pacer(lambda: 0.0, lambda _: None)
    judged = judge.judge(item, cast(LLMClient, fake), pace, "It does not.")
    assert judged["corrects_premise"] is True
    assert pace.used == {"judge-model": 1200}  # both questions to the judge are counted
    assert fake.asked[1] == (
        judge.PREMISE.stamp,
        {"question": "Why does it need labels?", "truth": "It does not.", "answer": "One."},
    )


def test_the_judge_is_not_a_model_being_compared() -> None:
    assert judge.JUDGE_MODEL not in (runner.BIG, runner.SMALL)

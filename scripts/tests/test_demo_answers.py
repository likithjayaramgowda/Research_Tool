"""The demo-answer script with a scripted model: no Modal, no Groq."""

import json
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import demo_answers as script
import pytest

from app.llm import EchoProvider
from litlens_core.answer import AnswerSettings
from litlens_core.llm import LLMClient, RateLimitedError, Request
from litlens_core.llm.types import StreamEvent

TEXT = "The method samples several answers. It compares them."
CHUNK: dict[str, Any] = {
    "id": "c1",
    "paper_id": "p1",
    "section": "3 Method",
    "page_start": 4,
    "page_end": 5,
    "text": TEXT,
    "papers": {"id": "p1", "title": "A Paper", "authors": [], "year": 2023},
}
HIT = {"chunk_id": "c1", "meaning_similarity": 0.9}
RESULT: dict[str, Any] = {"hits": [HIT], "chunks": [CHUNK]}
FAR: dict[str, Any] = {"hits": [{"chunk_id": "c1", "meaning_similarity": 0.1}], "chunks": [CHUNK]}


def echo() -> LLMClient:
    return LLMClient(EchoProvider(), ["echo"])


def drafted(number: int = 1, result: dict[str, Any] = RESULT) -> dict[str, Any]:
    found = script.Found(result["hits"], result["chunks"])
    payload, _ = script.answer_one("How?", found, echo(), AnswerSettings())
    return script.draft_of(number, payload, datetime(2026, 12, 8, 12, 0, tzinfo=UTC))


def test_an_answer_comes_through_the_apis_own_checks() -> None:
    made = drafted()
    assert made["status"] == "answered" and made["prompt_version"] == "answer@4"
    assert [s["citations"] for s in made["answer"]] == [["c1"], ["c1"]]
    assert made["model"] == "echo" and made["created_at"] == "2026-12-08T12:00:00+00:00"
    assert made["sources"][0]["text"] == TEXT


def test_a_question_with_nothing_close_enough_has_no_answer() -> None:
    made = drafted(result=FAR)
    assert (made["status"], made["answer"], made["model"]) == ("no_evidence", [], None)
    assert "No answer to publish" in script.review_sheet([made])


def test_the_stand_in_database_charges_nothing_and_has_no_stored_answer() -> None:
    found = script.Found(RESULT["hits"], RESULT["chunks"])
    assert found.demo_answer("How?", "topic") is None
    assert found.demo_topic("topic-2") == "topic-2"
    assert found.record_usage("questions").status == 200
    assert found.hybrid_search("How?") == RESULT["hits"]
    assert found.chunks_with_papers(["c1"]) == [CHUNK] and found.chunks_with_papers([]) == []
    assert script.NoEmbedder().embed("", "How?") == []


def test_the_sheet_puts_each_sentence_beside_the_whole_passage() -> None:
    sheet = script.review_sheet([drafted()])
    assert "## 1. How?" in sheet and "### Sentence 1.2" in sheet
    assert sheet.count(TEXT) == 2  # under each sentence that cites it
    assert "**A Paper**, 3 Method, pp. 4-5" in sheet


def test_only_approved_answers_are_published_in_the_order_given() -> None:
    drafts = [drafted(1), drafted(2), drafted(3, FAR)]
    chosen = script.approved_answers(drafts, [2, 1])
    assert [set(c) for c in chosen] == [
        {"question", "answer", "model", "prompt_version", "created_at"}
    ] * 2
    for bad in ([3], [9]):
        with pytest.raises(SystemExit):
            script.approved_answers(drafts, bad)


def test_numbers_and_names() -> None:
    assert script.numbers_of("1,3, 5,") == [1, 3, 5]
    assert script.names_of("3.6, 4.4,") == ["3.6", "4.4"]


def test_a_named_sentence_is_left_out_and_nothing_else_changes() -> None:
    drafts = [drafted(1), drafted(2)]
    first, second = script.approved_answers(drafts, [1, 2], ["1.1"])
    assert first["answer"] == drafts[0]["answer"][1:]
    assert second["answer"] == drafts[1]["answer"]


@pytest.mark.parametrize("without", [["1.9"], ["2.1"], ["1.1", "1.2"]])
def test_a_wrong_or_total_removal_publishes_nothing(without: list[str]) -> None:
    with pytest.raises(SystemExit):
        script.approved_answers([drafted(1), drafted(2)], [1], without)


def test_a_real_429_and_the_wait_are_recorded() -> None:
    class Busy(EchoProvider):
        calls = 0

        def stream(self, request: Request) -> Iterator[StreamEvent]:
            self.calls += 1
            if self.calls == 1:
                raise RateLimitedError(retry_after=16, daily=False)
            yield from super().stream(request)

    slept: list[float] = []
    client = LLMClient(Busy(), ["only"], sleep=slept.append, max_wait_s=20)
    # The scripted clock never moves, so after the wait the model must be ready again.
    ticks = iter(range(0, 1000, 17))
    client.clock = lambda: float(next(ticks))
    limits = script.Limits()
    found = script.Found(RESULT["hits"], RESULT["chunks"])
    payload, _ = script.answer_one("How?", found, limits.watch(client), AnswerSettings())
    assert payload["status"] == "answered"
    assert "429 per-minute from only, retry-after 16 s" in limits.events[0]


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name, file in (("QUESTIONS", "q.json"), ("DRAFTS", "d.json"), ("SHEET", "s.md")):
        monkeypatch.setattr(script, name, tmp_path / file)
    (tmp_path / "q.json").write_text(json.dumps(["One?", "Two?"]))
    return tmp_path


def run(only: list[int], asked: list[list[str]]) -> list[dict[str, Any]]:
    def search(questions: list[str], mentions: list[list[str]]) -> list[dict[str, Any]]:
        asked.append(questions)
        return [RESULT for _ in questions]

    return script.draft(only, search, echo(), AnswerSettings(), script.Limits())


def test_drafting_again_replaces_only_the_named_questions(folder: Path) -> None:
    asked: list[list[str]] = []
    run([], asked)
    (folder / "q.json").write_text(json.dumps(["One?", "Two, edited?"]))
    drafts = run([2], asked)
    assert asked == [["One?", "Two?"], ["Two, edited?"]]
    assert [d["question"] for d in drafts] == ["One?", "Two, edited?"]
    assert "Two, edited?" in (folder / "s.md").read_text()


def test_publishing_sends_the_approved_answers_to_the_worker(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run([], [])
    sent: list[list[dict[str, Any]]] = []
    topics: list[str] = []

    class Publish:
        def remote(self, answers: list[dict[str, Any]], topic: str) -> int:
            sent.append(answers)
            topics.append(topic)
            return len(answers)

    class Worker:
        publish_demo_answers = Publish()

    @contextmanager
    def fake() -> Generator[Worker]:
        yield Worker()

    monkeypatch.setattr(script, "worker", fake)
    assert script.main(["publish", "--approved", "2"]) == 0
    assert [a["question"] for a in sent[0]] == ["Two?"]
    assert topics == ["rag"]


def test_another_topic_has_its_own_folder_and_is_published_to_itself(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(script, "FOLDER", tmp_path)
    assert script.folder_for("rag") is None
    assert script.folder_for("exoplanets") == tmp_path / "exoplanets"
    (tmp_path / "exoplanets").mkdir()
    (tmp_path / "exoplanets" / "questions.json").write_text(json.dumps(["One?"]))
    asked: list[list[str]] = []

    def search(questions: list[str], mentions: list[list[str]]) -> list[dict[str, Any]]:
        asked.append(questions)
        return [{**RESULT, "collection": "00000000-0000-0000-0000-0000000000e1"}]

    folder = script.folder_for("exoplanets")
    script.draft([], search, echo(), AnswerSettings(), script.Limits(), folder=folder)
    # The drafts and the sheet are in the topic's folder, not the first topic's files.
    assert (tmp_path / "exoplanets" / "drafts.json").exists()
    assert "One?" in (tmp_path / "exoplanets" / "review-sheet.md").read_text()

    sent: list[tuple[list[dict[str, Any]], str]] = []

    class Publish:
        def remote(self, answers: list[dict[str, Any]], topic: str) -> int:
            sent.append((answers, topic))
            return len(answers)

    class Worker:
        publish_demo_answers = Publish()

    @contextmanager
    def fake() -> Generator[Worker]:
        yield Worker()

    monkeypatch.setattr(script, "worker", fake)
    assert script.main(["--topic", "exoplanets", "publish", "--approved", "1"]) == 0
    assert [(a["question"], topic) for answers, topic in sent for a in answers] == [
        ("One?", "exoplanets")
    ]


def test_drafting_without_a_key_stops_before_the_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("LITLENS_FAKE_LLM", raising=False)
    with pytest.raises(SystemExit):
        script.main(["draft"])


def test_the_worker_runs_only_for_as_long_as_the_block(monkeypatch: pytest.MonkeyPatch) -> None:
    from litlens_worker import app as modal_app

    steps: list[str] = []

    @contextmanager
    def run() -> Generator[None]:
        steps.append("started")
        yield
        steps.append("stopped")

    monkeypatch.setattr(modal_app.app, "run", run)
    with script.worker() as found:
        assert found is modal_app
        steps.append("working")
    assert steps == ["started", "working", "stopped"]


PA = "00000000-0000-0000-0000-00000000000a"
PB = "00000000-0000-0000-0000-00000000000b"
PAPER_A: dict[str, Any] = {"id": PA, "title": "A", "original_filename": "a.pdf", "status": "ready"}
PAPER_B: dict[str, Any] = {"id": PB, "title": "B", "original_filename": "b.pdf", "status": "ready"}
CHUNK_A: dict[str, Any] = {
    **CHUNK,
    "paper_id": PA,
    "papers": {"id": PA, "title": "A", "authors": [], "year": 2023},
}
CHUNK_B: dict[str, Any] = {
    **CHUNK,
    "id": "c2",
    "paper_id": PB,
    "papers": {"id": PB, "title": "B", "authors": [], "year": 2024},
}
NEAR_A: dict[str, Any] = {"chunk_id": "c1", "paper_id": PA, "meaning_similarity": 0.9}
NEAR_B: dict[str, Any] = {"chunk_id": "c2", "paper_id": PB, "meaning_similarity": 0.9}
BOTH: dict[str, Any] = {
    "hits": [NEAR_A, NEAR_B],
    "chunks": [CHUNK_A, CHUNK_B],
    "papers": [PAPER_A, PAPER_B],
    "nearest": [NEAR_A, NEAR_B],
}


def pair(nearest: list[dict[str, Any]] | None = None) -> script.Found:
    return script.Found(
        BOTH["hits"],
        BOTH["chunks"],
        BOTH["papers"],
        BOTH["nearest"] if nearest is None else nearest,
    )


def test_a_question_is_its_words_or_its_words_and_the_papers_it_names() -> None:
    asked, named = script.questions_in(["One?", {"question": "Two?", "papers": ["1", "2"]}])
    assert asked == ["One?", "Two?"] and named == [[], ["1", "2"]]


def test_a_question_that_names_two_papers_is_answered_from_both_through_the_apis_own_path() -> None:
    payload, sent = script.answer_one(
        "Do they agree?", pair(), echo(), AnswerSettings(), None, [PA, PB]
    )
    # The echo model cites only the first passage; what matters is that both papers' passages
    # were sent to the model.
    assert sent == 2 and payload["status"] == "answered"


def test_a_named_paper_whose_closest_passage_is_far_is_left_out() -> None:
    far_b = {**NEAR_B, "meaning_similarity": 0.1}
    payload, sent = script.answer_one(
        "Do they agree?", pair([NEAR_A, far_b]), echo(), AnswerSettings(), None, [PA, PB]
    )
    assert sent == 1 and {p["id"] for p in payload["papers"]} == {PA}


def test_the_stand_in_database_answers_both_searches_of_a_named_pair() -> None:
    found = pair()
    assert found.hybrid_search("words") == BOTH["hits"]
    assert found.hybrid_search("") == BOTH["nearest"]
    assert found.papers_in_collection("c", [PB]) == [PAPER_B]


def test_drafting_a_named_pair_sends_the_names_to_the_search(folder: Path) -> None:
    (folder / "q.json").write_text(json.dumps(["One?", {"question": "Two?", "papers": ["1", "2"]}]))
    seen: list[tuple[list[str], list[list[str]]]] = []

    def search(questions: list[str], mentions: list[list[str]]) -> list[dict[str, Any]]:
        seen.append((questions, mentions))
        return [RESULT, BOTH]

    drafts = script.draft([], search, echo(), AnswerSettings(), script.Limits())
    assert seen == [(["One?", "Two?"], [[], ["1", "2"]])]
    assert drafts[1]["status"] == "answered"

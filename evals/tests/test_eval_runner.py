"""Asking the golden questions: pacing, retries, and what is kept of each answer."""

# Test fakes are lambdas, which strict mode cannot type.
# pyright: reportUnknownLambdaType=false, reportUnknownArgumentType=false
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import HTTPException

import runner
from app import questions
from app.supabase import Reply
from golden import Gold, Item
from litlens_core.answer.prompt import Source
from litlens_core.llm import ProviderExhaustedError, RateLimitedError, Request
from litlens_core.llm.prompts import Prompt
from litlens_core.llm.types import Completion, Delta, Finished, StreamEvent, Usage

ITEM = Item("A01", "what", "What does @Ragas measure?", "r", (Gold("ragas", 3, 3, "the idea"),))
IDS = {"ragas": "p1"}


class Time:
    def __init__(self) -> None:
        self.now = 0.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def pacer(time: Time) -> runner.Pacer:
    return runner.Pacer(time.clock, time.sleep, a_minute=6000)


def test_the_configurations_differ_in_one_thing_each() -> None:
    base = runner.CONFIGS["baseline"]
    assert (base.model, base.top_n, base.min_similarity, base.keyword) == (
        runner.BIG,
        10,
        0.85,
        "all",
    )
    assert runner.CONFIGS["20b-first"].model == runner.SMALL
    assert runner.CONFIGS["any-word"].keyword == "any"
    assert runner.CONFIGS["threshold-084"].settings().min_similarity == 0.84
    assert runner.CONFIGS["top5"].settings().top_n == 5
    assert base.settings().min_similarity == 0.85


def test_a_model_rests_long_enough_to_earn_its_tokens_back() -> None:
    time = Time()
    pace = pacer(time)
    pace.wait("m")
    pace.spent("m", 3000)  # half a minute's worth
    pace.spent("m", 3000)  # and another half
    pace.wait("other")
    assert time.slept == []
    pace.wait("m")
    assert time.slept == [60.0]
    assert pace.used == {"m": 6000}


class Fake:
    def complete(self, request: Request) -> Completion:
        return Completion("x", Usage())

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        yield Delta("x")
        yield Finished(Usage())


def test_noting_remembers_the_model_asked() -> None:
    noting = runner.Noting(Fake())
    assert noting.complete(Request("a", ())).text == "x"
    assert noting.last == "a"
    assert len(list(noting.stream(Request("b", ())))) == 2
    assert noting.last == "b"


def test_client_for_asks_one_model_only() -> None:
    client, noting = runner.client_for(Fake(), "b")
    assert list(client.models) == ["b"]
    assert isinstance(noting, runner.Noting)


class OutForTheDay(Fake):
    def __init__(self) -> None:
        self.asked: list[str] = []

    def complete(self, request: Request) -> Completion:
        self.asked.append(request.model)
        raise RateLimitedError(retry_after=3600, daily=True)


def test_a_model_out_of_quota_stops_instead_of_falling_back() -> None:
    provider = OutForTheDay()
    client, _ = runner.client_for(provider, runner.BIG)
    with pytest.raises(ProviderExhaustedError):
        client.complete(Prompt("p", "1", "s", "u"))
    assert provider.asked == [runner.BIG]


@pytest.mark.parametrize(
    ("keyword", "called"),
    [
        ("all", "/rest/v1/rpc/hybrid_search"),
        ("any", f"/rest/v1/rpc/{runner.ANY_WORD_FUNCTION}"),
    ],
)
def test_the_database_swaps_the_search_function_only_for_any_word(
    keyword: str, called: str
) -> None:
    paths: list[str] = []

    def send(method: str, path: str, headers: object, body: object) -> Reply:
        paths.append(path)
        return Reply(200, [])

    db = runner.EvalDb("http://127.0.0.1", "key", send, keyword)
    db._call("POST", "/rest/v1/rpc/hybrid_search", {})
    db._call("GET", "/rest/v1/papers")
    assert paths == [called, "/rest/v1/papers"]


def test_nothing_is_metered_and_no_stored_answer_is_used() -> None:
    def send(*_: object) -> Reply:
        raise AssertionError("nothing should be sent")

    db = runner.EvalDb("http://127.0.0.1", "key", send)
    assert db.record_usage("question") == Reply(200, 0)
    assert db.begin_question() == "eval"
    db.end_question("eval")
    assert db.demo_answer("q", "topic") is None
    assert runner.caller(db).db is db


def test_cached_vectors_are_returned_and_a_missing_one_says_what_to_do() -> None:
    cached = runner.Cached({"q": [1.0]})
    assert cached.embed("", "q") == [1.0]
    with pytest.raises(RuntimeError, match="vectors"):
        cached.embed("", "other")


def services(time: Time) -> questions.Services:
    return questions.Services(
        runner.Cached({}), lambda: pytest.fail("no model"), runner.CONFIGS["baseline"].settings(),
        clock=time.clock,
    )  # fmt: skip


def db() -> runner.EvalDb:
    return runner.EvalDb("http://127.0.0.1", "key", lambda *_: Reply(200, []))


@pytest.mark.parametrize(
    ("paper", "text", "found"),
    [("p1", "about the idea here", True), ("p2", "about the idea", False), ("p1", "no", False)],
)
def test_retrieve_looks_for_the_gold_text_in_the_right_paper(
    monkeypatch: pytest.MonkeyPatch, paper: str, text: str, found: bool
) -> None:
    asked: list[object] = []

    def find(who: object, question: str, scope: str, svc: object, papers: object) -> object:
        asked.append((question, scope, papers))
        return questions.Evidence([Source(1, "c1", paper, text, 3, 3)], {}, best_similarity=0.9)

    monkeypatch.setattr(questions, "mentioned_papers", lambda who, scope, ids: ids)
    monkeypatch.setattr(questions, "find_evidence", find)
    assert runner.retrieve(ITEM, db(), services(Time()), IDS) == {
        "found": [found],
        "best_similarity": 0.9,
    }
    assert asked == [("What does Ragas measure?", "demo", ["p1"])]


def payload(**changes: Any) -> dict[str, Any]:
    return {
        "status": "answered",
        "sentences": [{"id": "s1", "text": "It does.", "citations": ["c9", "c3"]}],
        "sources": [{"chunk_id": "c3", "text": "three"}, {"chunk_id": "c9", "text": "nine"}],
        "removed": 0,
        "not_covered": None,
        "sources_sent": 10,
        "model": "m",
        "prompt_version": "answer@4",
        "usage": {"input_tokens": 900, "output_tokens": 100},
        "timing": {"first_token_s": 0.4},
        **changes,
    }


def test_record_numbers_the_cited_passages() -> None:
    kept = runner.record(ITEM, payload(), "m", 1.5)
    assert kept["sentences"] == [{"text": "It does.", "cites": [2, 1]}]
    assert kept["passages"] == {"1": "three", "2": "nine"}
    assert (kept["model"], kept["first_delta_s"], kept["model_first_token_s"]) == ("m", 1.5, 0.4)
    assert kept["question"] == "What does Ragas measure?"


def test_record_names_no_model_when_the_search_refused() -> None:
    refused = payload(status="no_evidence", sentences=[], sources=[], sources_sent=0, timing=None)
    assert runner.record(ITEM, refused, "left over", None)["model"] is None


def scripted(monkeypatch: pytest.MonkeyPatch, noting: runner.Noting, *turns: Any) -> list[Any]:
    """Each call to the API's ask() plays the next turn: an error code, or a list of events."""
    requests: list[Any] = []
    queue = list(turns)

    def ask(who: object, request: object, svc: object) -> Iterator[dict[str, Any]]:
        requests.append(request)
        turn = queue.pop(0)
        if isinstance(turn, str):
            raise HTTPException(429, {"code": turn})
        noting.last = "m"
        yield from turn

    monkeypatch.setattr(questions, "ask", ask)
    return requests


def run_answer(time: Time, noting: runner.Noting) -> dict[str, Any]:
    return runner.answer(ITEM, db(), services(time), IDS, noting, pacer(time), "m")


GOOD = [{"type": "delta", "text": "It"}, {"type": "final", "answer": payload()}]


def test_answer_sends_the_mentions_and_paces_the_model_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    time, noting = Time(), runner.Noting(Fake())
    requests = scripted(monkeypatch, noting, GOOD)
    pace = pacer(time)
    kept = runner.answer(ITEM, db(), services(time), IDS, noting, pace, "m")
    assert (requests[0].paper_ids, requests[0].scope) == (["p1"], "demo")
    assert (kept["status"], kept["model"], kept["first_delta_s"]) == ("answered", "m", 0.0)
    assert pace.ready["m"] == 10.0  # 1,000 tokens at 6,000 a minute


def test_a_busy_provider_is_waited_for(monkeypatch: pytest.MonkeyPatch) -> None:
    time, noting = Time(), runner.Noting(Fake())
    scripted(monkeypatch, noting, "provider_busy", GOOD)
    assert run_answer(time, noting)["status"] == "answered"
    assert time.slept == [60]


@pytest.mark.parametrize(
    ("turns", "error"),
    [
        (["provider_busy"] * runner.BUSY_TRIES, HTTPException),
        (["provider_exhausted"], runner.OutOfQuotaError),
        (["provider_down"], HTTPException),
        ([[{"type": "error", "code": "broke"}]], RuntimeError),
    ],
)
def test_other_refusals_stop_the_question(
    monkeypatch: pytest.MonkeyPatch, turns: list[Any], error: type[Exception]
) -> None:
    time, noting = Time(), runner.Noting(Fake())
    requests = scripted(monkeypatch, noting, *turns)
    with pytest.raises(error):
        run_answer(time, noting)
    assert len(requests) == len(turns)

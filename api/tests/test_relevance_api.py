"""POST /api/v1/topics/{id}/relevance with a pretend Supabase and a scripted model (slice 3.2).

What the fakes SEE proves the order: the model refuses to run unless `relevance` was charged, and
the embedder records the topic text and the caller's own token.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fake_llm import FakeClock, FakeProvider
from fake_supabase import FakeSupabase
from fastapi.testclient import TestClient
from test_questions import (
    AUTH,
    C1,
    C2,
    C3,
    MODEL,
    P1,
    P2,
    TEXT1,
    TEXT2,
    TEXT3,
    FakeEmbedder,
    chunk_row,
    hit,
)

from app import embedding, questions, relevance
from app.main import app
from app.supabase import Reply
from litlens_core.answer import AnswerSettings
from litlens_core.llm import LLMClient, Request, Usage
from litlens_core.llm.types import Completion

client = TestClient(app)
COLLECTION = "22222222-2222-2222-2222-222222222222"
C4 = "cccccccc-0000-0000-0000-000000000004"
TOPIC = "Sleep and attention in shift workers"
TEXT4 = "City centres changed after office workers stayed home for two years."
PROSE = (
    "We followed two hundred shift workers for a month and compared their sleep logs with a "
    "computer task. The pattern held in every group we studied, and it was largest in the people "
    "who slept least on work nights. We also report what the workers did on their days off."
)
LEAD1 = f"{TEXT1} {PROSE}"
LEAD2 = f"{TEXT4} {PROSE.replace('shift workers', 'office workers')}"


class CheckedProvider(FakeProvider):
    """Fails the test if the model is called before a relevance check was charged."""

    database: FakeSupabase | None = None

    def complete(self, request: Request) -> Completion:
        assert self.database is not None
        kinds = [c.body["kind"] for c in self.database.made("POST", "/rest/v1/rpc/record_usage")]
        assert "relevance" in kinds, "the model was called before the check was charged"
        return super().complete(request)


def verdicts(*items: dict[str, Any]) -> str:
    return json.dumps({"verdicts": list(items)})


def one(paper: int, label: str, reason: str, *sources: int) -> dict[str, Any]:
    return {"paper": paper, "label": label, "reason": reason, "sources": list(sources)}


#: P1's lead is passage 1 and its best hit 2; P2's lead is passage 3 and its best hit 4.
GOOD = verdicts(
    one(1, "relevant", "It links irregular bedtimes to attention errors.", 1, 2),
    one(2, "not_relevant", "The passages read are about city centres and do not show a link.", 3),
)


class Rig:
    def __init__(self, supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> None:
        self.supabase = supabase
        self.provider = CheckedProvider({MODEL: [GOOD]}, usage=Usage(3100, 260))
        self.provider.database = supabase
        self.embedder = FakeEmbedder()
        self.steps: list[str] = []
        self.unconfigured = False
        supabase.collections = [{"id": COLLECTION, "research_topic": TOPIC}]
        supabase.papers = [
            {"id": P1, "title": "Sleep", "status": "ready", "collection_id": COLLECTION},
            {"id": P2, "title": "Cities", "status": "ready", "collection_id": COLLECTION},
        ]
        supabase.chunk_rows = [
            {**chunk_row(C1, P1, LEAD1, 1, "Sleep"), "ordinal": 1},
            {**chunk_row(C2, P1, TEXT2, 2, "Sleep"), "ordinal": 2},
            {**chunk_row(C3, P2, LEAD2, 1, "Cities"), "ordinal": 1},
            {**chunk_row(C4, P2, TEXT3, 2, "Cities"), "ordinal": 2},
        ]
        # One answer for both papers: the code keeps only each paper's own passages.
        supabase.search = Reply(200, [hit(C2, P1, 0.9, 1), hit(C4, P2, 0.9, 2)])
        monkeypatch.setattr(relevance, "services", self.services)

    def services(self) -> questions.Services:
        clock = FakeClock()

        def llm() -> LLMClient:
            if self.unconfigured:
                raise RuntimeError("no key")
            return LLMClient(self.provider, [MODEL], sleep=clock.sleep, clock=clock)

        return questions.Services(
            embedder=self.embedder,
            client=llm,
            settings=AnswerSettings(min_similarity=0.8),
            step=self.steps.append,
        )

    def check(self, papers: list[str] | None = None, topic: str = COLLECTION) -> Any:
        body = {"paper_ids": [P1, P2] if papers is None else papers}
        return client.post(f"/api/v1/topics/{topic}/relevance", json=body, headers=AUTH)

    def says(self, text: str) -> None:
        self.provider.script[MODEL] = [text]


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(supabase, monkeypatch)


def saved(supabase: FakeSupabase) -> list[dict[str, Any]]:
    return [row for c in supabase.made("POST", "/rest/v1/relevance") for row in c.body]


def kinds(supabase: FakeSupabase) -> list[str]:
    return [c.body["kind"] for c in supabase.made("POST", "/rest/v1/rpc/record_usage")]


def code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


# ── a check is made ─────────────────────────────────────────────────────────────────────────
def test_two_papers_are_judged_in_one_call_checked_and_saved_with_the_topic(rig: Rig) -> None:
    response = rig.check()
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [(r["paper_id"], r["status"], r["verdict"]) for r in results] == [
        (P1, "checked", "relevant"),
        (P2, "checked", "not-relevant"),
    ]
    assert results[0]["citations"] == [C1, C2] and results[1]["citations"] == [C3]
    first, second = saved(rig.supabase)
    assert first["topic"] == TOPIC and first["prompt_version"] == "relevance@1"
    assert (first["paper_id"], second["verdict"]) == (P1, "not-relevant")
    assert {p["id"] for p in response.json()["papers"]} == {P1, P2}
    assert response.json()["usage"] == {"input_tokens": 3100, "output_tokens": 260}


def test_one_call_is_one_charge_and_the_model_runs_once_after_it(rig: Rig) -> None:
    rig.check()
    assert kinds(rig.supabase).count("relevance") == 1
    assert len(rig.provider.seen) == 1
    assert rig.supabase.made("POST", "/rest/v1/rpc/record_usage")[0].body["kind"] == "relevance"


def test_the_topic_is_embedded_once_with_the_callers_token(rig: Rig) -> None:
    rig.check()
    assert rig.embedder.texts == [TOPIC] and rig.embedder.tokens == ["a.b.c"]


def test_each_paper_is_searched_on_its_own_and_the_slot_is_taken_and_freed(rig: Rig) -> None:
    rig.check()
    searches = rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    assert [s.body["only_papers"] for s in searches] == [[P1], [P2]]
    assert len(rig.supabase.made("POST", "/rest/v1/rpc/end_question")) == 1
    assert rig.steps[:4] == ["validate", "slot", "charge", "embed"]


def test_the_model_sees_the_papers_in_separate_blocks_with_their_own_passages(rig: Rig) -> None:
    rig.check()
    (request,) = rig.provider.seen
    text = request.messages[-1].content
    one_block, two_block = text.split("=== Paper 2")
    assert "Paper 1: Sleep" in one_block and TEXT1 in one_block and TEXT4 not in one_block
    assert TEXT4 in two_block and TEXT1 not in two_block
    assert TOPIC in text


def test_a_papers_card_is_never_used_as_evidence(rig: Rig) -> None:
    rig.check()
    paths = {c.path for c in rig.supabase.calls}
    assert not any("paper_cards" in p for p in paths)


# ── the checks in code ──────────────────────────────────────────────────────────────────────
def test_a_verdict_citing_the_other_papers_passage_is_not_saved(rig: Rig) -> None:
    rig.says(
        verdicts(
            one(1, "relevant", "It links bedtimes to attention errors.", 1, 3),
            one(2, "partly", "The passages read are about city centres.", 3),
        )
    )
    response = rig.check()
    results = response.json()["results"]
    assert results[0] == {"paper_id": P1, "status": "not_checked", "problem": "wrong_paper"}
    assert results[1]["status"] == "checked"
    assert [r["paper_id"] for r in saved(rig.supabase)] == [P2]


def test_a_not_relevant_reason_about_the_whole_paper_is_not_saved(rig: Rig) -> None:
    rig.says(
        verdicts(
            one(1, "relevant", "It links irregular bedtimes to attention errors.", 1),
            one(2, "not_relevant", "The paper is unrelated to the topic.", 3),
        )
    )
    results = rig.check().json()["results"]
    assert results[1] == {"paper_id": P2, "status": "not_checked", "problem": "overclaim"}


def test_a_paper_the_model_skipped_is_not_checked_and_nothing_else_is_lost(rig: Rig) -> None:
    rig.says(verdicts(one(1, "partly", "It links irregular bedtimes to attention errors.", 1)))
    results = rig.check().json()["results"]
    assert [r["status"] for r in results] == ["checked", "not_checked"]
    assert results[1]["problem"] == "missing"


def test_nothing_kept_saves_nothing_and_an_earlier_verdict_is_left_alone(rig: Rig) -> None:
    rig.says(verdicts())
    response = rig.check()
    assert response.status_code == 200
    assert rig.supabase.made("POST", "/rest/v1/relevance") == []


# ── refusals, before anything is charged ────────────────────────────────────────────────────
def test_no_topic_text_is_refused_before_the_charge(rig: Rig) -> None:
    rig.supabase.collections = [{"id": COLLECTION, "research_topic": "  "}]
    assert code(rig.check()) == "topic_text_empty"
    assert kinds(rig.supabase) == [] and rig.provider.seen == []


def test_a_foreign_or_missing_topic_a_paper_outside_it_and_a_bad_id_are_refused(rig: Rig) -> None:
    assert code(rig.check(topic="33333333-3333-3333-3333-333333333333")) == "topic_not_found"
    assert code(rig.check(topic="nope")) == "topic_not_found"
    assert (
        code(rig.check(papers=["bbbbbbbb-0000-0000-0000-000000000009"])) == "paper_not_in_library"
    )
    assert code(rig.check(papers=["not-an-id"])) == "paper_not_in_library"
    assert code(rig.check(papers=[])) == "paper_not_in_library"
    assert kinds(rig.supabase) == []


def test_more_than_four_papers_in_one_call_are_refused(rig: Rig) -> None:
    ids = [f"aaaaaaaa-0000-0000-0000-00000000000{n}" for n in range(1, 6)]
    assert code(rig.check(papers=ids)) == "too_many_papers"
    assert kinds(rig.supabase) == []


def test_a_paper_still_processing_is_refused(rig: Rig) -> None:
    rig.supabase.papers[0]["status"] = "processing"
    assert code(rig.check()) == "paper_not_ready"
    assert kinds(rig.supabase) == []


def test_an_unconfigured_model_is_refused_before_the_charge(rig: Rig) -> None:
    rig.unconfigured = True
    assert code(rig.check()) == "ai_not_configured"
    assert kinds(rig.supabase) == []


def test_a_demo_session_is_refused_as_not_allowed(rig: Rig) -> None:
    rig.supabase.user = Reply(200, {"id": "u", "is_anonymous": True})
    assert code(rig.check()) == "anonymous_not_allowed"
    assert kinds(rig.supabase) == []


def test_another_check_in_flight_is_refused_before_the_charge(rig: Rig) -> None:
    rig.supabase.slot = Reply(200, None)
    assert code(rig.check()) == "question_in_flight"
    assert kinds(rig.supabase) == []


@pytest.mark.parametrize("refusal", ["allowance_spent", "ceiling_reached"])
def test_a_refused_charge_stops_everything_and_frees_nothing_it_did_not_take(
    rig: Rig, refusal: str
) -> None:
    rig.supabase.usage = Reply(429, {"message": refusal, "code": refusal})
    assert code(rig.check()) == refusal
    assert rig.provider.seen == [] and rig.embedder.texts == []
    assert len(rig.supabase.made("POST", "/rest/v1/rpc/end_question")) == 1


def test_an_embedding_that_fails_is_refused_after_the_charge_and_the_slot_is_freed(
    rig: Rig,
) -> None:
    rig.embedder.error = embedding.EmbedError("unavailable")
    assert code(rig.check()) == "search_unavailable"
    assert kinds(rig.supabase) == ["relevance"]
    assert len(rig.supabase.made("POST", "/rest/v1/rpc/end_question")) == 1


def test_a_paper_with_no_passages_is_reported_and_the_model_is_not_called(rig: Rig) -> None:
    rig.supabase.chunk_rows = []
    rig.supabase.search = Reply(200, [])
    response = rig.check()
    assert [r["status"] for r in response.json()["results"]] == ["not_checked"] * 2
    assert rig.provider.seen == []
    assert kinds(rig.supabase) == ["relevance"]  # charged: the work of reading was done

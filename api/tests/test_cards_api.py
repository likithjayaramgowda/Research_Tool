"""POST /api/v1/papers/{id}/card with a pretend Supabase and a scripted model (slice 3.1, D43).

The order is checked by what the fakes SEE: the scripted model refuses to run unless a card has
already been charged, and the embedder fails the test if anything asks it for a vector (a card
uses stored vectors).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fake_llm import FakeClock, FakeProvider
from fake_supabase import FakeSupabase
from fastapi.testclient import TestClient
from test_questions import AUTH, C1, C2, C3, MODEL, P1, TEXT1, TEXT2, TEXT3, chunk_row, hit

from app import cards, questions
from app.main import app
from app.supabase import Reply
from litlens_core.answer import AnswerSettings
from litlens_core.cards import FIELDS
from litlens_core.cards.phrases import PHRASES
from litlens_core.llm import LLMClient, ProviderRejectedError, RateLimitedError, Request, Usage
from litlens_core.llm.types import Completion

client = TestClient(app)
COLLECTION = "22222222-2222-2222-2222-222222222222"


def sentence(text: str, *sources: int) -> dict[str, Any]:
    return {"text": text, "sources": list(sources)}


def model_card(**fields: Any) -> str:
    """What the model says: every field null unless given."""
    return json.dumps({name: fields.get(name) for name in FIELDS})


GOOD = model_card(
    question=[sentence("Does irregular sleep hurt attention?", 1)],
    findings=[
        sentence("Bedtimes that varied went with 31% more attention errors.", 1),
        sentence("Timed light reduced drift.", 2),
    ],
)


class NoEmbedder:
    def embed(self, token: str, text: str) -> list[float]:
        raise AssertionError("a card must not ask for an embedding")


class CheckedProvider(FakeProvider):
    """Fails the test if the model is called before a card was charged."""

    database: FakeSupabase | None = None

    def complete(self, request: Request) -> Completion:
        assert self.database is not None
        kinds = [c.body["kind"] for c in self.database.made("POST", "/rest/v1/rpc/record_usage")]
        assert "paper_card" in kinds, "the model was called before the card was charged"
        return super().complete(request)


class Rig:
    def __init__(self, supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> None:
        self.supabase = supabase
        self.provider = CheckedProvider({MODEL: [GOOD]}, usage=Usage(4300, 310))
        self.provider.database = supabase
        self.steps: list[str] = []
        self.unconfigured = False
        supabase.papers = [
            {
                "id": P1,
                "title": "Sleep Regularity and Attention",
                "status": "ready",
                "collection_id": COLLECTION,
            }
        ]
        supabase.chunk_rows = [
            chunk_row(C1, P1, TEXT1, 1, "Sleep Regularity and Attention"),
            chunk_row(C2, P1, TEXT2, 5, "Sleep Regularity and Attention"),
            chunk_row(C3, P1, TEXT3, 2, "Sleep Regularity and Attention"),
        ]
        supabase.search = Reply(200, [hit(C2, P1, 0.9, 1), hit(C1, P1, 0.8, 2)])
        monkeypatch.setattr(cards, "services", self.services)

    def services(self) -> questions.Services:
        clock = FakeClock()

        def llm() -> LLMClient:
            if self.unconfigured:
                raise RuntimeError("no key")
            return LLMClient(self.provider, [MODEL], sleep=clock.sleep, clock=clock)

        return questions.Services(
            embedder=NoEmbedder(),
            client=llm,
            settings=AnswerSettings(min_similarity=0.8),
            step=self.steps.append,
        )

    def make(self, paper: str = P1) -> Any:
        return client.post(f"/api/v1/papers/{paper}/card", headers=AUTH)

    def says(self, text: str) -> None:
        self.provider.script[MODEL] = [text]


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(supabase, monkeypatch)


def saved(supabase: FakeSupabase) -> list[dict[str, Any]]:
    return [c.body for c in supabase.made("POST", "/rest/v1/paper_cards")]


def kinds(supabase: FakeSupabase) -> list[str]:
    return [c.body["kind"] for c in supabase.made("POST", "/rest/v1/rpc/record_usage")]


def freed(supabase: FakeSupabase, times: int = 1) -> bool:
    return len(supabase.made("POST", "/rest/v1/rpc/end_question")) == times


# ── a card is made ──────────────────────────────────────────────────────────────────────────
def test_a_card_is_made_checked_and_saved_with_the_students_own_token(rig: Rig) -> None:
    response = rig.make()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "made" and body["paper_id"] == P1 and body["removed"] == 0
    assert [s["text"] for s in body["fields"]["findings"]] == [
        "Bedtimes that varied went with 31% more attention errors.",
        "Timed light reduced drift.",
    ]
    assert body["fields"]["findings"][1]["citations"] == [C2]  # source 2 is the second passage
    assert body["fields"]["method"] == []
    assert {s["chunk_id"] for s in body["sources"]} == {C1, C2}
    (row,) = saved(rig.supabase)
    assert row["paper_id"] == P1 and row["prompt_version"] == "card@1" and row["model"] == MODEL
    assert row["question"] == "Does irregular sleep hurt attention?"
    assert row["method"] is None
    assert row["citations"]["findings"][0] == {
        "text": "Bedtimes that varied went with 31% more attention errors.",
        "chunks": [C1],
    }
    assert "created_at" in row


def test_the_card_is_charged_once_before_the_model_and_tokens_are_tallied(rig: Rig) -> None:
    rig.make()
    assert kinds(rig.supabase)[0] == "paper_card"
    assert kinds(rig.supabase).count("paper_card") == 1
    assert kinds(rig.supabase)[1:] == ["input_tokens", "output_tokens"]
    assert freed(rig.supabase)


def test_the_remaining_cards_come_back(rig: Rig) -> None:
    rig.supabase.usage = Reply(200, 7)
    assert rig.make().json()["remaining"] == 7


def test_five_searches_limited_to_this_paper_with_the_fixed_phrases_and_no_embedding(
    rig: Rig,
) -> None:
    rig.make()  # NoEmbedder would have failed it
    searches = [c.body for c in rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")]
    assert [s["query_text"] for s in searches] == [PHRASES[name] for name in FIELDS]
    assert all(s["only_papers"] == [P1] and s["collection"] == COLLECTION for s in searches)
    assert all(s["match_count"] == 3 and len(s["query_embedding"]) > 100 for s in searches)


def test_the_first_passage_comes_first_and_nothing_is_sent_twice(rig: Rig) -> None:
    rig.make()
    (request,) = rig.provider.seen
    text = request.messages[1].content
    assert text.index("[1] ") < text.index(TEXT1) < text.index("[2] ") < text.index(TEXT2)
    assert text.count(TEXT1) == 1 and text.count(TEXT2) == 1
    assert TEXT3 not in text  # never found by a search and not first
    assert request.max_tokens == cards.CARD_MAX_OUTPUT_TOKENS and request.json_schema is not None


# ── the checks ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("claim", "why"),
    [
        (sentence("It was found without any citation."), "uncited"),
        (sentence("It cites a passage that was never sent.", 9), "wrong source number"),
        (sentence("It reports a 47% drop in errors.", 1), "a number not in the cited passage"),
        (sentence('It says "something nobody wrote".', 1), "a quote not in the passage"),
    ],
)
def test_a_sentence_that_fails_a_check_is_removed_and_the_rest_stay(
    claim: dict[str, Any], why: str, rig: Rig
) -> None:
    rig.says(model_card(findings=[claim, sentence("Timed light reduced drift.", 2)]))
    body = rig.make().json()
    assert body["status"] == "made" and body["removed"] == 1, why
    assert [s["text"] for s in body["fields"]["findings"]] == ["Timed light reduced drift."]


def test_a_number_is_checked_against_the_passage_it_cites_not_another(rig: Rig) -> None:
    rig.says(model_card(findings=[sentence("Errors rose by 31% in the first study.", 2)]))
    body = rig.make().json()  # 31% is in passage 1, but the sentence cites passage 2
    assert body["status"] == "empty" and saved(rig.supabase) == []


def test_a_field_with_nothing_left_is_empty_but_the_card_is_kept(rig: Rig) -> None:
    rig.says(
        model_card(
            method=[sentence("Uncited.")],
            findings=[sentence("Timed light reduced drift.", 2)],
        )
    )
    body = rig.make().json()
    assert body["status"] == "made" and body["fields"]["method"] == []
    (row,) = saved(rig.supabase)
    assert row["method"] is None and "method" not in row["citations"]


def test_when_every_field_is_empty_nothing_is_saved_and_it_says_so(rig: Rig) -> None:
    rig.says(model_card())
    body = rig.make().json()
    assert body["status"] == "empty" and body["message"] == cards.EMPTY_MESSAGE
    assert saved(rig.supabase) == []
    assert kinds(rig.supabase)[0] == "paper_card"  # it was still charged
    assert all(body["fields"][name] == [] for name in FIELDS)
    assert freed(rig.supabase)


def test_a_paper_with_no_passages_costs_a_card_and_saves_nothing(rig: Rig) -> None:
    rig.supabase.chunk_rows = []
    rig.supabase.search = Reply(200, [])
    body = rig.make().json()
    assert body["status"] == "empty" and rig.provider.seen == [] and saved(rig.supabase) == []
    assert freed(rig.supabase)


def test_a_failed_save_is_an_error_and_the_old_card_is_untouched(rig: Rig) -> None:
    rig.supabase.card_saved = Reply(403, {"code": "42501"})
    response = rig.make()
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "supabase_unavailable"


# ── refusals ────────────────────────────────────────────────────────────────────────────────
def test_a_paper_that_is_not_the_students_is_refused_before_any_charge(rig: Rig) -> None:
    rig.supabase.papers = []
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (404, "paper_not_found")
    assert kinds(rig.supabase) == [] and rig.provider.seen == []


def test_a_paper_that_is_not_ready_is_refused_before_any_charge(rig: Rig) -> None:
    rig.supabase.papers[0]["status"] = "reading"
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (409, "paper_not_ready")
    assert kinds(rig.supabase) == []


def test_a_bad_id_is_refused_before_any_charge(rig: Rig) -> None:
    assert rig.make("not-an-id").status_code == 404
    assert kinds(rig.supabase) == []


def test_a_demo_session_is_refused_before_any_charge(rig: Rig) -> None:
    rig.supabase.user = Reply(200, {"id": "u", "is_anonymous": True})
    response = rig.make()
    assert response.status_code == 403
    assert kinds(rig.supabase) == [] and rig.provider.seen == []


def test_no_key_is_refused_before_any_charge(rig: Rig) -> None:
    rig.unconfigured = True
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (503, "ai_not_configured")
    assert kinds(rig.supabase) == []


def test_a_question_in_flight_blocks_a_card_and_charges_nothing(rig: Rig) -> None:
    rig.supabase.slot = Reply(200, None)
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (429, "question_in_flight")
    assert kinds(rig.supabase) == []


@pytest.mark.parametrize("code", ["allowance_spent", "ceiling_reached"])
def test_a_spent_allowance_refuses_before_the_model_and_frees_the_slot(code: str, rig: Rig) -> None:
    rig.supabase.usage = Reply(429, {"code": code, "message": code})
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (429, code)
    assert rig.provider.seen == [] and saved(rig.supabase) == []
    assert freed(rig.supabase)


def test_a_busy_model_says_so_keeps_the_charge_and_frees_the_slot(rig: Rig) -> None:
    rig.provider.script[MODEL] = [RateLimitedError(45)]
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (429, "provider_busy")
    assert kinds(rig.supabase).count("paper_card") == 1  # charged, never refunded
    assert saved(rig.supabase) == []
    assert freed(rig.supabase)


def test_a_model_that_cannot_match_the_schema_is_an_outage_not_a_card(rig: Rig) -> None:
    rig.says("this is not json")
    response = rig.make()
    assert (response.status_code, response.json()["detail"]["code"]) == (
        503,
        "provider_unavailable",
    )
    assert saved(rig.supabase) == [] and freed(rig.supabase)


def test_a_rejected_request_is_an_outage_too(rig: Rig) -> None:
    rig.provider.script[MODEL] = [ProviderRejectedError(400, "context_length_exceeded")]
    assert rig.make().status_code == 503
    assert freed(rig.supabase)


def test_the_source_cap_keeps_the_best_ranked_passages(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cards, "CARD_SOURCE_CHARS", len(TEXT1) + 5)
    rig.make()
    (request,) = rig.provider.seen
    assert TEXT1 in request.messages[1].content and TEXT2 not in request.messages[1].content

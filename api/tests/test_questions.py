"""POST /api/v1/questions with a pretend Supabase, a pretend embedder and a scripted model.

No network and no real model anywhere. The flow's order is checked by what the fakes SEE (the
scripted model refuses to run unless the question has already been charged), not by a list of
step names a refactor could keep correct while the behaviour changed.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from fake_llm import FakeClock, FakeProvider
from fake_supabase import ANON_KEY, URL, USER, FakeSupabase
from fastapi.testclient import TestClient

from app import embedding, questions
from app.errors import api_error
from app.main import app
from app.session import Caller
from app.supabase import Reply, UserSupabase
from litlens_core.answer import AnswerSettings
from litlens_core.llm import (
    GroqProvider,
    LLMClient,
    ProviderRejectedError,
    ProviderUnavailableError,
    RateLimitedError,
    Request,
    Usage,
)
from litlens_core.llm.types import StreamEvent

client = TestClient(app)
AUTH = {"Authorization": "Bearer a.b.c"}
MODEL = "fake-model"
DEMO = "00000000-0000-0000-0000-0000000000de"

P1, P2 = "aaaaaaaa-0000-0000-0000-000000000001", "aaaaaaaa-0000-0000-0000-000000000002"
C1, C2, C3 = (f"cccccccc-0000-0000-0000-00000000000{n}" for n in (1, 2, 3))

TEXT1 = "Bedtimes that varied by more than ninety minutes went with 31% more attention errors."
TEXT2 = "Timed light reduced drift by about a third in rotating workers."
TEXT3 = "Participants wore sleep trackers for four weeks."


def chunk_row(chunk_id: str, paper_id: str, text: str, page: int, title: str) -> dict[str, Any]:
    return {
        "id": chunk_id,
        "paper_id": paper_id,
        "section": "Results",
        "page_start": page,
        "page_end": page,
        "text": text,
        "papers": {
            "id": paper_id,
            "title": title,
            "authors": [{"family": "Calloway", "given": "Aisha"}],
            "year": 2023,
            "journal": None,
            "volume": None,
            "issue": None,
            "page_range": None,
            "doi": None,
            "publisher": None,
            "page_count": 18,
            "arxiv_id": "2309.15217",
            "metadata_sources": {"title": "pdf"},
        },
    }


def hit(chunk_id: str, paper_id: str, similarity: float | None, rank: int) -> dict[str, Any]:
    return {
        "chunk_id": chunk_id,
        "paper_id": paper_id,
        "keyword_rank": rank,
        "meaning_rank": rank if similarity is not None else None,
        "meaning_similarity": similarity,
        "rrf_score": 1 / (60 + rank),
    }


class FakeEmbedder:
    def __init__(self, error: embedding.EmbedError | None = None) -> None:
        self.error = error
        self.tokens: list[str] = []
        self.texts: list[str] = []

    def embed(self, token: str, text: str) -> list[float]:
        self.tokens.append(token)
        self.texts.append(text)
        if self.error:
            raise self.error
        return [0.1] * 384


class CheckedProvider(FakeProvider):
    """A scripted model that fails the test if it is called before the question was charged."""

    database: FakeSupabase | None = None

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        assert self.database is not None
        charged = [
            c
            for c in self.database.made("POST", "/rest/v1/rpc/record_usage")
            if c.body["kind"] == "question"
        ]
        assert charged, "the model was called before the question was charged"
        yield from super().stream(request)


GOOD = "Irregular bedtimes went with more attention errors [1]. Timed light reduced drift [2]."


class Rig:
    """One request's worth of fakes, wired into the route."""

    def __init__(self, supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> None:
        self.supabase = supabase
        self.embedder = FakeEmbedder()
        self.provider = CheckedProvider({MODEL: [GOOD]}, usage=Usage(4700, 120))
        self.provider.database = supabase
        self.settings = AnswerSettings(min_similarity=0.8)
        self.steps: list[str] = []
        self.unconfigured = False
        supabase.chunk_rows = [
            chunk_row(C1, P1, TEXT1, 4, "Sleep Regularity and Attention"),
            chunk_row(C2, P2, TEXT2, 9, "Timed Light and Drift"),
            chunk_row(C3, P1, TEXT3, 2, "Sleep Regularity and Attention"),
        ]
        supabase.search = Reply(
            200, [hit(C1, P1, 0.91, 1), hit(C2, P2, 0.86, 2), hit(C3, P1, 0.7, 3)]
        )
        monkeypatch.setattr(questions, "services", self.services)

    def services(self) -> questions.Services:
        clock = FakeClock()

        def llm() -> LLMClient:
            if self.unconfigured:
                raise api_error("not_configured")
            return LLMClient(self.provider, [MODEL], sleep=clock.sleep, clock=clock)

        return questions.Services(
            embedder=self.embedder,
            client=llm,
            settings=self.settings,
            step=self.steps.append,
        )

    def ask(
        self, question: str = "Does irregular sleep affect attention?", scope: str = "library"
    ) -> Any:
        return client.post(
            "/api/v1/questions", headers=AUTH, json={"question": question, "scope": scope}
        )


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(supabase, monkeypatch)


def events(response: Any) -> list[dict[str, Any]]:
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line]


def final(response: Any) -> dict[str, Any]:
    (found,) = [e for e in events(response) if e["type"] == "final"]
    return found["answer"]


def code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def usage_calls(supabase: FakeSupabase) -> list[tuple[str, int]]:
    return [
        (c.body["kind"], c.body.get("amount", 1))
        for c in supabase.made("POST", "/rest/v1/rpc/record_usage")
    ]


# ── the happy path ──────────────────────────────────────────────────────────────────────────
def test_a_question_is_answered_with_checked_citations(rig: Rig) -> None:
    response = rig.ask()
    assert response.headers["content-type"].startswith("application/x-ndjson")
    sequence = events(response)
    assert sequence[0] == {"type": "start", "remaining": 1}
    assert sequence[-1]["type"] == "final"
    streamed = "".join(e["text"] for e in sequence if e["type"] == "delta")
    assert streamed.split() == GOOD.split()  # the draft is the model's words, markers and all

    answer = final(response)
    assert answer["status"] == "answered" and answer["removed"] == 0
    assert [(s["id"], s["text"], s["citations"]) for s in answer["sentences"]] == [
        ("s1", "Irregular bedtimes went with more attention errors.", [C1]),
        ("s2", "Timed light reduced drift.", [C2]),
    ]
    assert [(s["chunk_id"], s["page_start"], s["text"]) for s in answer["sources"]] == [
        (C1, 4, TEXT1),
        (C2, 9, TEXT2),
    ]
    assert {p["id"]: p["title"] for p in answer["papers"]} == {
        P1: "Sleep Regularity and Attention",
        P2: "Timed Light and Drift",
    }
    assert answer["papers"][0]["authors"] == [{"family": "Calloway", "given": "Aisha"}]
    assert answer["papers"][0]["arxiv_id"] == "2309.15217"  # the web cites it as a preprint
    assert (answer["model"], answer["prompt_version"]) == (MODEL, "answer@4")
    assert answer["sources_sent"] == 3  # three passages were sent; two were cited
    assert answer["usage"] == {"input_tokens": 4700, "output_tokens": 120}
    assert set(answer["timing"]) >= {"embed_s", "search_s", "fetch_s", "first_token_s", "total_s"}


def test_only_the_cited_passages_and_their_papers_are_returned(rig: Rig) -> None:
    rig.provider.script[MODEL] = ["Errors rose [1]."]
    answer = final(rig.ask())
    assert [s["chunk_id"] for s in answer["sources"]] == [C1]
    assert [p["id"] for p in answer["papers"]] == [P1]


def test_the_model_is_sent_numbered_sources_in_rank_order_and_a_capped_output(rig: Rig) -> None:
    rig.supabase.chunk_rows.reverse()  # PostgREST gives no order: rank must come from the search
    rig.ask("Does irregular sleep affect attention?")
    (request,) = rig.provider.seen
    system, user = request.messages
    assert "ONLY the numbered sources" in system.content
    assert user.content.index(f"[1] Sleep Regularity and Attention (page 4, Results)\n{TEXT1}")
    assert user.content.index("[2] Timed Light and Drift (page 9, Results)")
    assert user.content.endswith("Question: Does irregular sleep affect attention?")
    assert request.max_tokens == 800


def test_sources_are_numbered_by_search_rank_not_by_the_order_rows_come_back(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C2, P2, 0.93, 1), hit(C1, P1, 0.91, 2)])
    rig.provider.script[MODEL] = ["Light helped [1]. Bedtimes mattered [2]."]
    answer = final(rig.ask())
    assert [s["citations"] for s in answer["sentences"]] == [[C2], [C1]]
    (request,) = rig.provider.seen
    assert request.messages[1].content.index("[1] Timed Light") < request.messages[1].content.index(
        "[2] Sleep Regularity"
    )


def test_an_anonymous_visitors_answer_is_never_saved_even_if_the_scope_were_the_library(
    rig: Rig,
) -> None:
    db = UserSupabase(URL, ANON_KEY, "a.b.c", rig.supabase.send)
    visitor = Caller(user_id=USER, is_anonymous=True, token="a.b.c", db=db)
    payload: dict[str, Any] = {"sentences": [], "model": MODEL, "prompt_version": "answer@1"}
    assert questions._save(visitor, "library", "Q?", payload, True) is False  # pyright: ignore[reportPrivateUsage]
    assert rig.supabase.calls == []


def test_the_search_uses_the_settings_and_the_callers_own_token(rig: Rig) -> None:
    rig.settings = AnswerSettings(min_similarity=0.8, top_n=5, candidates=12, rrf_k=50)
    rig.ask()
    (search,) = rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    assert search.headers["Authorization"] == "Bearer a.b.c"
    assert (search.body["match_count"], search.body["candidates"], search.body["rrf_k"]) == (
        5,
        12,
        50,
    )
    assert search.body["collection"] == "22222222-2222-2222-2222-222222222222"
    assert search.body["query_text"] == "Does irregular sleep affect attention?"
    assert search.body["query_embedding"].startswith("[0.1,0.1,")
    assert rig.embedder.tokens == ["a.b.c"]


def test_the_default_is_ten_chunks(rig: Rig) -> None:
    rig.ask()
    (search,) = rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    assert search.body["match_count"] == 10


# ── the order of the steps ──────────────────────────────────────────────────────────────────
def test_the_steps_run_in_the_documented_order(rig: Rig) -> None:
    rig.ask()
    assert rig.steps == ["validate", "slot", "charge", "embed", "search", "model", "verify", "save"]


def test_the_charge_is_the_first_thing_the_database_sees_and_comes_before_the_model(
    rig: Rig,
) -> None:
    rig.ask()  # CheckedProvider fails the test if the model ran first
    first = rig.supabase.calls[0]
    assert (first.path, first.body) == ("/auth/v1/user", None) or first.body == {
        "kind": "question",
        "amount": 1,
    }
    kinds = [c.path.rsplit("/", 1)[-1] for c in rig.supabase.calls]
    assert kinds.index("record_usage") < kinds.index("hybrid_search")


def test_the_model_is_called_exactly_once(rig: Rig) -> None:
    rig.ask()
    assert len(rig.provider.seen) == 1


# ── step 1: validation costs nothing ────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("question", "expected"),
    [("", "question_empty"), ("   \n\t ", "question_empty"), ("x" * 501, "question_too_long")],
)
def test_a_bad_question_is_refused_before_anything_is_charged(
    rig: Rig, question: str, expected: str
) -> None:
    response = rig.ask(question)
    assert (response.status_code, code(response)) == (422, expected)
    assert usage_calls(rig.supabase) == []
    assert rig.embedder.texts == [] and rig.provider.seen == []


def test_a_question_of_exactly_the_limit_is_accepted_and_spaces_are_tidied(rig: Rig) -> None:
    rig.ask("  What   is\n this?  ")
    assert rig.embedder.texts == ["What is this?"]
    assert rig.ask("x" * 500).status_code == 200


# ── step 3: charging ────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("refusal", ["allowance_spent", "ceiling_reached"])
def test_a_refused_charge_stops_everything_and_says_which_limit(rig: Rig, refusal: str) -> None:
    rig.supabase.question_charge = Reply(429, {"code": refusal, "message": "TODO(copy)"})
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, refusal)
    assert rig.embedder.texts == []
    assert rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search") == []
    assert rig.provider.seen == []


def test_a_refusal_is_read_from_the_code_field_as_the_real_meter_sends_it(rig: Rig) -> None:
    """Found by the first browser run: private.refuse puts our word in `code`, not `message`."""
    rig.supabase.question_charge = Reply(
        429, {"code": "something_new", "message": "allowance_spent"}
    )
    response = rig.ask()
    assert (response.status_code, code(response)) == (502, "supabase_unavailable")


def test_an_unexpected_answer_from_the_meter_is_not_taken_as_permission(rig: Rig) -> None:
    rig.supabase.question_charge = Reply(500, {"message": "boom"})
    response = rig.ask()
    assert (response.status_code, code(response)) == (502, "supabase_unavailable")
    assert rig.provider.seen == []


def test_each_question_is_charged_once(rig: Rig) -> None:
    rig.ask()
    assert [k for k, _ in usage_calls(rig.supabase) if k == "question"] == ["question"]


# ── step 4: embedding ───────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("kind", "status", "expected"),
    [
        ("spent", 429, "allowance_spent"),
        ("refused", 401, "not_signed_in"),
        ("unavailable", 502, "search_unavailable"),
    ],
)
def test_embedding_failures_become_plain_refusals(
    rig: Rig, kind: str, status: int, expected: str
) -> None:
    rig.embedder.error = embedding.EmbedError(kind)
    response = rig.ask()
    assert (response.status_code, code(response)) == (status, expected)
    assert rig.provider.seen == []


# ── step 5: searching ───────────────────────────────────────────────────────────────────────
def test_a_failed_search_is_a_plain_refusal_and_the_model_is_not_called(rig: Rig) -> None:
    rig.supabase.search = Reply(404, {"message": "function not found"})
    response = rig.ask()
    assert (response.status_code, code(response)) == (502, "search_unavailable")
    assert rig.provider.seen == []


def test_the_demo_is_searched_when_asked_for(rig: Rig) -> None:
    rig.ask(scope="demo")
    (search,) = rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    assert search.body["collection"] == DEMO
    assert rig.supabase.made("GET", "/rest/v1/collections") == []  # the library is not even read


# ── step 6: refusing before the model ───────────────────────────────────────────────────────
def test_a_weak_match_is_refused_without_calling_the_model_and_is_not_refunded(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.55, 1), hit(C2, P2, 0.5, 2)])
    response = rig.ask("What is the capital of France?")
    sequence = events(response)
    assert sequence[0] == {"type": "start", "remaining": 1}
    answer = final(response)
    assert answer["status"] == "no_evidence"
    assert answer["message"] == "I can't find this in your papers."
    assert answer["sentences"] == [] and answer["sources"] == []
    assert answer["remaining"] == 1
    assert rig.provider.seen == []  # the model was never called
    assert rig.supabase.made("GET", "/rest/v1/chunks") == []  # not even the passages were read
    assert [k for k, _ in usage_calls(rig.supabase)] == ["question"]  # charged, never refunded
    assert "model" not in rig.steps


def test_the_threshold_is_inclusive_and_a_setting(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.8, 1)])
    assert final(rig.ask())["status"] == "answered"  # exactly at the minimum
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.799, 1)])
    assert final(rig.ask())["status"] == "no_evidence"
    rig.settings = AnswerSettings(min_similarity=0.5)
    assert final(rig.ask())["status"] == "answered"


def test_a_passage_the_source_cap_drops_is_logged_with_a_count(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.9, 1), hit(C3, P1, 0.8, 2)])
    rig.settings = AnswerSettings(min_similarity=0.5, max_source_chars=1)
    with caplog.at_level("WARNING", logger="litlens.questions"):
        final(rig.ask())
    assert "the source cap dropped 1 of 2 passages (cap 1 characters)" in caplog.text


def test_nothing_is_logged_when_every_passage_fits(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.9, 1), hit(C3, P1, 0.8, 2)])
    with caplog.at_level("WARNING", logger="litlens.questions"):
        final(rig.ask())
    assert "source cap" not in caplog.text


def test_the_best_chunk_counts_not_the_first(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C3, P1, 0.6, 1), hit(C1, P1, 0.9, 2)])
    assert final(rig.ask())["status"] == "answered"


@pytest.mark.parametrize(
    "found",
    [[], [{"chunk_id": C1, "paper_id": P1, "meaning_similarity": None}]],
    ids=["nothing found", "keyword hits only"],
)
def test_no_meaning_match_at_all_is_a_refusal(rig: Rig, found: list[dict[str, Any]]) -> None:
    rig.supabase.search = Reply(200, found)
    assert final(rig.ask())["status"] == "no_evidence"
    assert rig.provider.seen == []


def test_a_student_with_no_library_yet_gets_the_refusal_not_an_error(rig: Rig) -> None:
    rig.supabase.collections = []
    answer = final(rig.ask())
    assert answer["status"] == "no_evidence"
    assert rig.provider.seen == [] and rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search") == []


# ── step 7: the model ───────────────────────────────────────────────────────────────────────
def test_every_model_out_of_quota_is_a_429_with_its_own_code_and_no_refund(rig: Rig) -> None:
    rig.provider.script[MODEL] = [RateLimitedError(600, daily=True)]
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, "provider_exhausted")
    assert [k for k, _ in usage_calls(rig.supabase)] == ["question"]  # charged once, no refund


def test_a_per_minute_limit_says_busy_and_is_still_charged(rig: Rig) -> None:
    rig.provider.script[MODEL] = [RateLimitedError(45)]
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, "provider_busy")
    assert [k for k, _ in usage_calls(rig.supabase)] == ["question"]


def test_a_provider_outage_is_a_503(rig: Rig) -> None:
    rig.provider.script[MODEL] = [ProviderUnavailableError("down")]
    response = rig.ask()
    assert (response.status_code, code(response)) == (503, "provider_unavailable")


def test_a_rejected_request_never_shows_the_providers_words(rig: Rig) -> None:
    rig.provider.script[MODEL] = [ProviderRejectedError(400, "context_length_exceeded")]
    response = rig.ask()
    assert (response.status_code, code(response)) == (503, "provider_unavailable")
    assert "context_length" not in response.text


def test_a_model_that_is_not_configured_is_refused_before_the_charge(rig: Rig) -> None:
    rig.unconfigured = True
    response = rig.ask()
    assert (response.status_code, code(response)) == (503, "ai_not_configured")
    assert usage_calls(rig.supabase) == []


# ── step 8: verification ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "kept", "removed"),
    [
        ("Errors rose [1]. Light helped [2]. Napping is best.", 2, 1),  # no citation
        ("Errors rose [1]. Light helped [2]. Something else [7].", 2, 1),  # not a source sent
        ('Errors rose [1]. Light helped [2]. They said "45% more errors" [1].', 2, 1),  # bad quote
        (
            'Errors rose [1]. Light helped [2]. Light "reduced drift by about a third" [2].',
            3,
            0,
        ),  # good quote
    ],
)
def test_a_failing_sentence_is_removed_and_counted_never_shown_cited(
    rig: Rig, text: str, kept: int, removed: int
) -> None:
    rig.provider.script[MODEL] = [text]
    answer = final(rig.ask())
    assert (answer["status"], len(answer["sentences"]), answer["removed"]) == (
        "answered",
        kept,
        removed,
    )
    shown = " ".join(s["text"] for s in answer["sentences"])
    assert "Napping" not in shown and "Something else" not in shown and "45%" not in shown


def test_a_cited_source_that_was_not_sent_cannot_appear_in_the_sources(rig: Rig) -> None:
    rig.provider.script[MODEL] = ["Errors rose [1]. Light helped [2]. Invented [8]."]
    answer = final(rig.ask())
    assert {s["chunk_id"] for s in answer["sources"]} == {C1, C2}


def test_a_mostly_failing_answer_becomes_a_refusal_and_is_not_saved(rig: Rig) -> None:
    rig.provider.script[MODEL] = ["Errors rose [1]. Nothing cited. Also nothing. Nor this."]
    answer = final(rig.ask())
    assert answer["status"] == "unverified"
    assert (
        answer["message"] == "I couldn't put together an answer I could check against your papers."
    )
    assert answer["sentences"] == [] and answer["sources"] == []
    assert answer["removed"] == 3
    assert rig.supabase.made("POST", "/rest/v1/messages") == []
    assert answer["usage"] == {"input_tokens": 4700, "output_tokens": 120}  # the tokens were spent


def test_the_not_covered_line_comes_back_as_its_own_field_never_as_a_sentence(rig: Rig) -> None:
    rig.provider.script[MODEL] = ["Errors rose [1].\nNOT COVERED: the papers give no dose."]
    answer = final(rig.ask())
    assert answer["status"] == "answered"
    assert [(s["text"], s["citations"]) for s in answer["sentences"]] == [("Errors rose.", [C1])]
    assert answer["not_covered"] == "the papers give no dose."
    assert all("kind" not in s for s in answer["sentences"])


def test_an_uncited_sentence_that_sounds_like_a_gap_note_is_removed_like_any_other(
    rig: Rig,
) -> None:
    rig.provider.script[MODEL] = ["Errors rose [1]. The sources do not give a dose."]
    answer = final(rig.ask())
    assert [s["text"] for s in answer["sentences"]] == ["Errors rose."]
    assert (answer["removed"], answer["not_covered"]) == (1, None)


def test_a_reply_that_only_says_not_covered_is_the_not_found_refusal_with_the_models_words(
    rig: Rig,
) -> None:
    rig.provider.script[MODEL] = ["NOT COVERED: the papers do not say how metrics are computed."]
    answer = final(rig.ask())
    assert answer["status"] == "no_evidence"
    assert answer["message"] == "I can't find this in your papers."
    assert answer["not_covered"] == "the papers do not say how metrics are computed."
    assert answer["sentences"] == [] and answer["sources"] == []
    assert rig.supabase.made("POST", "/rest/v1/messages") == []  # a refusal is not saved
    assert answer["usage"] == {"input_tokens": 4700, "output_tokens": 120}  # but it cost tokens


def test_a_bare_not_covered_tag_is_still_the_not_found_refusal(rig: Rig) -> None:
    rig.provider.script[MODEL] = ["NOT COVERED:"]
    answer = final(rig.ask())
    assert (answer["status"], answer["not_covered"]) == ("no_evidence", "")


def test_citations_in_lenticular_brackets_are_read_and_still_checked(rig: Rig) -> None:
    rig.provider.script[MODEL] = ["Errors rose【1】. Naps help【9】."]
    answer = final(rig.ask())
    assert [(s["text"], s["citations"]) for s in answer["sentences"]] == [("Errors rose.", [C1])]
    assert answer["removed"] == 1


# ── step 9: saving, and who is not saved ────────────────────────────────────────────────────
def test_a_signed_in_answer_is_saved_with_its_citations_model_and_prompt_version(rig: Rig) -> None:
    rig.ask()
    posts = rig.supabase.made("POST", "/rest/v1/messages")
    assert [p.body[0]["role"] for p in posts] == ["user", "assistant"]
    question, answer = (p.body[0] for p in posts)
    assert question["content"] == "Does irregular sleep affect attention?"
    assert answer["collection_id"] == "22222222-2222-2222-2222-222222222222"
    assert (
        answer["content"]
        == "Irregular bedtimes went with more attention errors. Timed light reduced drift."
    )
    assert answer["answer"] == [
        {
            "id": "s1",
            "text": "Irregular bedtimes went with more attention errors.",
            "citations": [C1],
        },
        {"id": "s2", "text": "Timed light reduced drift.", "citations": [C2]},
    ]
    assert (answer["model"], answer["prompt_version"]) == (MODEL, "answer@4")
    assert all(p.headers["Authorization"] == "Bearer a.b.c" for p in posts)


def test_tokens_are_recorded_after_the_answer(rig: Rig) -> None:
    rig.ask()
    assert usage_calls(rig.supabase) == [
        ("question", 1),
        ("input_tokens", 4700),
        ("output_tokens", 120),
    ]


def test_an_anonymous_visitor_is_charged_but_nothing_is_stored(rig: Rig) -> None:
    rig.supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    response = rig.ask(scope="demo")
    assert final(response)["status"] == "answered"
    assert rig.supabase.made("POST", "/rest/v1/messages") == []  # D23
    assert rig.supabase.made("GET", "/rest/v1/collections") == []
    assert [k for k, _ in usage_calls(rig.supabase)] == [
        "question",
        "input_tokens",
        "output_tokens",
    ]


def test_an_anonymous_visitor_cannot_ask_a_library_they_do_not_have(rig: Rig) -> None:
    rig.supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    response = rig.ask(scope="library")
    assert (response.status_code, code(response)) == (403, "library_needs_account")
    assert usage_calls(rig.supabase) == []


def test_a_signed_in_student_asking_the_demo_is_not_saved_either(rig: Rig) -> None:
    rig.ask(scope="demo")
    assert rig.supabase.made("POST", "/rest/v1/messages") == []  # RLS: the demo is not theirs


def test_a_failed_save_does_not_spoil_the_answer(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig.supabase.saved = Reply(500, {"message": "boom"})
    assert final(rig.ask())["status"] == "answered"
    assert "was not saved" in caplog.text


def test_the_connection_stays_open_until_saving_and_tallying_are_done(rig: Rig) -> None:
    rig.ask()
    assert rig.supabase.closed == 1
    assert rig.supabase.log[-2:] == ["POST /rest/v1/rpc/record_usage output_tokens", "CLOSE"]


def test_a_stream_that_breaks_after_it_started_ends_in_an_error_event(rig: Rig) -> None:
    class Breaking(CheckedProvider):
        def stream(self, request: Request) -> Iterator[StreamEvent]:
            iterator = super().stream(request)
            yield next(iterator)
            raise RateLimitedError(30)

    rig.provider = Breaking({MODEL: [GOOD]})
    rig.provider.database = rig.supabase
    sequence = events(rig.ask())
    assert sequence[-1]["type"] == "error" and sequence[-1]["code"] == "provider_unavailable"
    assert not any(e["type"] == "final" for e in sequence)
    assert rig.supabase.made("POST", "/rest/v1/messages") == []


# ── step 2: precomputed demo answers ────────────────────────────────────────────────────────
def demo_row(question: str) -> dict[str, Any]:
    return {
        "question": question,
        "model": "gpt-oss-120b",
        "prompt_version": "answer@1",
        "answer": [{"id": "s1", "text": "Light reduced drift.", "citations": [C2]}],
    }


def test_a_precomputed_demo_answer_costs_nothing(rig: Rig) -> None:
    rig.supabase.demo_answers = [demo_row("What helps shift workers?")]
    rig.unconfigured = True  # even with no AI configured, the demo's suggestions work
    response = rig.ask("What helps shift workers?", scope="demo")
    sequence = events(response)
    assert sequence[0] == {"type": "start", "remaining": None}
    answer = final(response)
    assert (answer["status"], answer["precomputed"]) == ("answered", True)
    assert [s["citations"] for s in answer["sentences"]] == [[C2]]
    assert [s["chunk_id"] for s in answer["sources"]] == [C2]
    assert [p["id"] for p in answer["papers"]] == [P2]
    assert usage_calls(rig.supabase) == []  # D24c: no charge, no tokens
    assert rig.embedder.texts == [] and rig.provider.seen == []


def test_a_precomputed_answer_is_matched_exactly_and_only_in_the_demo(rig: Rig) -> None:
    rig.supabase.demo_answers = [demo_row("What helps shift workers?")]
    rig.ask("What helps shift workers? Really?", scope="demo")
    assert len(rig.provider.seen) == 1  # no exact match: a live, charged question
    asked_before = len(rig.supabase.made("GET", "/rest/v1/demo_answers"))
    rig.ask("What helps shift workers?", scope="library")
    # A student's own library never consults the demo's stored answers, and gets a live answer.
    assert len(rig.supabase.made("GET", "/rest/v1/demo_answers")) == asked_before
    assert len(rig.provider.seen) == 2


def test_an_empty_stored_answer_is_not_served(rig: Rig) -> None:
    rig.supabase.demo_answers = [{**demo_row("What is RAG?"), "answer": []}]
    rig.ask("What is RAG?", scope="demo")
    assert len(rig.provider.seen) == 1


# ── identity ────────────────────────────────────────────────────────────────────────────────
def test_questions_need_a_session(rig: Rig) -> None:
    response = client.post("/api/v1/questions", json={"question": "Hi?", "scope": "demo"})
    assert (response.status_code, code(response)) == (401, "not_signed_in")


def test_an_unknown_scope_is_refused_by_validation(rig: Rig) -> None:
    response = client.post(
        "/api/v1/questions", headers=AUTH, json={"question": "Hi?", "scope": "everyone"}
    )
    assert response.status_code == 422
    assert usage_calls(rig.supabase) == []


# ── 【n】 in, [n]'s meaning out: shown and saved without any bracket (D35) ─────────────────────
def test_a_lenticular_reply_is_saved_clean_with_its_citations(rig: Rig) -> None:
    rig.provider.script[MODEL] = [
        "Bedtimes mattered【1†L1-L4】. Light helped［2］.\nNOT COVERED: the dose"
    ]
    response = rig.ask()
    answer = final(response)
    assert [s["citations"] for s in answer["sentences"]] == [[C1], [C2]]
    assert answer["not_covered"] == "the dose"
    saved = rig.supabase.made("POST", "/rest/v1/messages")[-1].body[0]
    assert saved["content"] == "Bedtimes mattered. Light helped."
    assert [s["citations"] for s in saved["answer"]] == [[C1], [C2]]
    for shown in (json.dumps(answer, ensure_ascii=False), json.dumps(saved, ensure_ascii=False)):
        assert not any(mark in shown for mark in ("【", "】", "［", "］", "NOT COVERED"))


# ── Groq's 429s through the real provider and client (D36) ──────────────────────────────────
class Groq:
    """The real Groq provider over a scripted HTTP transport, with a clock that only sleeps."""

    def __init__(self, rig: Rig, monkeypatch: pytest.MonkeyPatch, *refusals: httpx2.Response):
        self.queue = list(refusals)
        self.clock = FakeClock()
        self.calls = 0
        provider = GroqProvider(
            "gsk_test", http=httpx2.Client(transport=httpx2.MockTransport(self.handle))
        )
        self.client = LLMClient(
            provider, ["openai/gpt-oss-120b"], sleep=self.clock.sleep, clock=self.clock
        )
        services = rig.services

        def with_groq() -> questions.Services:
            found = services()
            found.client = lambda: self.client
            return found

        monkeypatch.setattr(questions, "services", with_groq)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.calls += 1
        if self.queue:
            return self.queue.pop(0)
        chunk = {"choices": [{"delta": {"content": GOOD}}]}
        return httpx2.Response(200, content=f"data: {json.dumps(chunk)}\n\ndata: [DONE]\n\n")


def too_many(retry_after: str | None = None, body: bytes = b"<html>") -> httpx2.Response:
    headers = {} if retry_after is None else {"retry-after": retry_after}
    return httpx2.Response(429, headers=headers, content=body)


def test_a_three_second_limit_is_waited_out_and_answered(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    groq = Groq(rig, monkeypatch, too_many("3"))
    assert final(rig.ask())["status"] == "answered"
    assert (groq.clock.slept, groq.calls) == ([pytest.approx(3)], 2)
    assert [k for k, _ in usage_calls(rig.supabase)].count("question") == 1


def test_a_second_refusal_after_the_wait_is_busy_not_another_wait(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    groq = Groq(rig, monkeypatch, too_many("3"), too_many("3"))
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, "provider_busy")
    assert (len(groq.clock.slept), groq.calls) == (1, 2)


def test_a_thirty_second_limit_is_refused_as_busy_without_waiting(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    groq = Groq(rig, monkeypatch, too_many("30"))
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, "provider_busy")
    assert (groq.clock.slept, groq.calls) == ([], 1)


def test_no_header_and_an_unreadable_message_gives_the_daily_refusal(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    groq = Groq(rig, monkeypatch, too_many())
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, "provider_exhausted")
    assert groq.clock.slept == []

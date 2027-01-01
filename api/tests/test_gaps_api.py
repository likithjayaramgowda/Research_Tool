"""Stated gaps and suggested ideas with a pretend Supabase and a scripted model (slice 3.3)."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fake_llm import FakeClock, FakeProvider
from fake_supabase import FakeSupabase
from fastapi.testclient import TestClient
from test_questions import AUTH, C1, C2, C3, MODEL, P1, P2, FakeEmbedder, chunk_row, hit

from app import gaps, questions
from app.main import app
from app.supabase import Reply
from litlens_core.answer import AnswerSettings
from litlens_core.llm import LLMClient, Request, Usage
from litlens_core.llm.types import Completion

client = TestClient(app)
COLLECTION = "22222222-2222-2222-2222-222222222222"
P3 = "aaaaaaaa-0000-0000-0000-000000000003"
LIMIT = "A limitation of this study is that we tested the method on English text only."
FUTURE = "In future work we plan to test the method on other languages and larger samples."
RESULT = "The method reached 91 percent accuracy on the benchmark overall."
LIMITS_TEXT = f"{LIMIT} {FUTURE}"
CONCLUSION = f"We conclude that it works. {RESULT}"


class CheckedProvider(FakeProvider):
    """Fails the test if the model is called before `gaps` was charged."""

    database: FakeSupabase | None = None

    def complete(self, request: Request) -> Completion:
        assert self.database is not None
        kinds = [c.body["kind"] for c in self.database.made("POST", "/rest/v1/rpc/record_usage")]
        assert "gaps" in kinds, "the model was called before the request was charged"
        return super().complete(request)


def stated(*items: dict[str, Any]) -> str:
    return json.dumps({"gaps": list(items)})


def gap(quote: str, label: str, source: int) -> dict[str, Any]:
    return {"quote": quote, "label": label, "source": source}


class Rig:
    def __init__(self, supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> None:
        self.supabase = supabase
        self.provider = CheckedProvider({MODEL: [stated()]}, usage=Usage(2500, 200))
        self.provider.database = supabase
        self.steps: list[str] = []
        self.unconfigured = False
        supabase.collections = [{"id": COLLECTION, "research_topic": "Sleep and attention"}]
        supabase.papers = [
            {"id": P1, "title": "Sleep", "status": "ready", "collection_id": COLLECTION}
        ]
        supabase.chunk_rows = [
            {**chunk_row(C1, P1, "Intro text here.", 1, "Sleep"), "ordinal": 1, "section": "Intro"},
            {**chunk_row(C2, P1, LIMITS_TEXT, 7, "Sleep"), "ordinal": 2, "section": "Limitations"},
            {**chunk_row(C3, P1, CONCLUSION, 8, "Sleep"), "ordinal": 3, "section": "Conclusion"},
        ]
        supabase.search = Reply(200, [hit(C2, P1, 0.9, 1)])
        monkeypatch.setattr(gaps, "services", self.services)

    def services(self) -> questions.Services:
        clock = FakeClock()

        def llm() -> LLMClient:
            if self.unconfigured:
                raise RuntimeError("no key")
            return LLMClient(self.provider, [MODEL], sleep=clock.sleep, clock=clock)

        return questions.Services(
            embedder=FakeEmbedder(),
            client=llm,
            settings=AnswerSettings(min_similarity=0.8),
            step=self.steps.append,
        )

    def find(self, paper: str = P1) -> Any:
        return client.post(f"/api/v1/papers/{paper}/gaps", headers=AUTH)

    def ideas(self, topic: str = COLLECTION) -> Any:
        return client.post(f"/api/v1/topics/{topic}/gap-ideas", headers=AUTH)

    def says(self, text: str) -> None:
        self.provider.script[MODEL] = [text]


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(supabase, monkeypatch)


def code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def kinds(supabase: FakeSupabase) -> list[str]:
    return [c.body["kind"] for c in supabase.made("POST", "/rest/v1/rpc/record_usage")]


def saved(supabase: FakeSupabase, table: str) -> list[dict[str, Any]]:
    return [c.body for c in supabase.made("POST", f"/rest/v1/{table}")]


# ── stated gaps ─────────────────────────────────────────────────────────────────────────────
def test_the_authors_own_words_are_found_checked_and_saved(rig: Rig) -> None:
    rig.says(
        stated(
            gap(LIMIT, "Only English text was tested", 1), gap(FUTURE, "Other languages next", 1)
        )
    )
    response = rig.find()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "found" and body["removed"] == 0
    assert [i["quote"] for i in body["items"]] == [LIMIT, FUTURE]
    assert body["items"][0]["label"] == "Only English text was tested"
    (row,) = saved(rig.supabase, "stated_gaps")
    assert row["paper_id"] == P1 and row["prompt_version"] == "stated-gaps@1"
    assert row["items"][0]["chunk"] == C2 and "created_at" in row


def test_headings_come_first_then_the_fixed_phrases_and_nothing_is_embedded(rig: Rig) -> None:
    rig.says(stated(gap(LIMIT, "Only English text was tested", 1)))
    rig.find()
    text = rig.provider.seen[0].messages[-1].content
    assert text.index(LIMITS_TEXT) < text.index(CONCLUSION)  # Limitations, then the conclusion
    assert "Intro text here." not in text  # not under a gap heading and not a search hit
    phrases = [
        c.body["query_text"] for c in rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    ]
    assert len(phrases) == 2 and all("authors" in p or "author" in p for p in phrases)
    assert all(
        c.body["only_papers"] == [P1]
        for c in rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    )


def test_a_sentence_that_only_reports_a_result_is_not_kept_as_a_gap(rig: Rig) -> None:
    rig.says(
        stated(
            gap(LIMIT, "Only English text was tested", 1),
            gap(RESULT, "It reached high accuracy", 2),
        )
    )
    body = rig.find().json()
    assert [i["quote"] for i in body["items"]] == [LIMIT] and body["removed"] == 1


def test_a_quote_that_is_not_in_the_passage_is_removed(rig: Rig) -> None:
    rig.says(
        stated(
            gap("A limitation is that the whole thing was done in a lab somewhere.", "Lab only", 1)
        )
    )
    body = rig.find().json()
    assert body["status"] == "none" and body["removed"] == 1
    assert body["message"] == "No stated gaps in the passages LitLens read."


def test_finding_nothing_is_saved_as_a_result_and_charged(rig: Rig) -> None:
    body = rig.find().json()
    assert body["status"] == "none" and body["items"] == []
    (row,) = saved(rig.supabase, "stated_gaps")
    assert row["items"] == []
    assert kinds(rig.supabase).count("gaps") == 1


def test_one_charge_one_call_and_the_slot_is_given_back(rig: Rig) -> None:
    rig.find()
    assert kinds(rig.supabase) == ["gaps", "input_tokens", "output_tokens"]
    assert len(rig.provider.seen) == 1
    assert len(rig.supabase.made("POST", "/rest/v1/rpc/end_question")) == 1
    assert rig.steps[:3] == ["validate", "slot", "charge"]


def test_stated_gaps_are_refused_before_any_charge_for_bad_requests(rig: Rig) -> None:
    assert code(rig.find("bbbbbbbb-0000-0000-0000-000000000009")) == "paper_not_found"
    assert code(rig.find("nope")) == "paper_not_in_library"
    rig.supabase.papers[0]["status"] = "processing"
    assert code(rig.find()) == "paper_not_ready"
    rig.supabase.papers[0]["status"] = "ready"
    rig.unconfigured = True
    assert code(rig.find()) == "ai_not_configured"
    rig.unconfigured = False
    rig.supabase.user = Reply(200, {"id": "u", "is_anonymous": True})
    assert code(rig.find()) == "anonymous_not_allowed"
    assert kinds(rig.supabase) == []


@pytest.mark.parametrize("refusal", ["allowance_spent", "ceiling_reached"])
def test_a_refused_charge_stops_before_the_model(rig: Rig, refusal: str) -> None:
    rig.supabase.usage = Reply(429, {"message": refusal, "code": refusal})
    assert code(rig.find()) == refusal
    assert rig.provider.seen == []
    assert len(rig.supabase.made("POST", "/rest/v1/rpc/end_question")) == 1


# ── ideas ───────────────────────────────────────────────────────────────────────────────────
def stated_row(paper: str, title: str, *quotes: str) -> dict[str, Any]:
    return {
        "paper_id": paper,
        "items": [{"quote": q, "label": "x", "chunk": C2, "page_start": 7} for q in quotes],
        "papers": {"title": title, "collection_id": COLLECTION, "status": "ready"},
    }


def set_gaps(rig: Rig, *rows: dict[str, Any]) -> None:
    rig.supabase.stated_rows = list(rows)
    rig.supabase.papers = [
        {"id": r["paper_id"], "title": "t", "status": "ready", "collection_id": COLLECTION}
        for r in rows
    ]


Q1 = "A limitation of this study is that we tested the method on English text only."
Q2 = "Only 40 participants took part, which limits what we can say about older workers."
Q3 = "Future work should look at raters who are not trained."


def ideas_text(*items: dict[str, Any]) -> str:
    return json.dumps({"ideas": list(items)})


def idea(text: str, why: str, *quotes: int) -> dict[str, Any]:
    return {"idea": text, "why": why, "quotes": list(quotes)}


@pytest.fixture
def three(rig: Rig) -> Rig:
    set_gaps(
        rig, stated_row(P1, "Sleep", Q1), stated_row(P2, "Cities", Q2), stated_row(P3, "Raters", Q3)
    )
    return rig


def test_ideas_need_the_stated_gaps_of_three_papers(rig: Rig) -> None:
    set_gaps(rig, stated_row(P1, "Sleep", Q1), stated_row(P2, "Cities", Q2))
    assert code(rig.ideas()) == "not_enough_gaps"
    set_gaps(
        rig, stated_row(P1, "Sleep"), stated_row(P2, "Cities", Q2), stated_row(P3, "Raters", Q3)
    )
    assert code(rig.ideas()) == "not_enough_gaps"  # a paper with no stated gaps does not count
    assert kinds(rig.supabase) == []


def test_an_idea_from_two_papers_is_kept_and_saved_with_the_papers_it_was_based_on(
    three: Rig,
) -> None:
    three.says(
        ideas_text(
            idea(
                "Test the method on other languages with more people.",
                "Two papers leave language and sample size open.",
                1,
                2,
            )
        )
    )
    response = three.ideas()
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "made" and len(body["ideas"]) == 1
    assert [q["paper_id"] for q in body["ideas"][0]["quotes"]] == [P1, P2]
    (row,) = saved(three.supabase, "gap_ideas")
    assert row["collection_id"] == COLLECTION and row["prompt_version"] == "gap-ideas@1"
    assert row["paper_ids"] == sorted([P1, P2, P3])
    assert kinds(three.supabase)[0] == "gaps"


def test_the_model_sees_only_the_checked_quotes_with_their_papers(three: Rig) -> None:
    three.ideas()
    text = three.provider.seen[0].messages[-1].content
    assert f'[1] (Sleep) "{Q1}"' in text and f'[2] (Cities) "{Q2}"' in text
    assert "Sleep and attention" in text  # the topic


def test_an_idea_from_one_paper_or_about_what_nobody_has_studied_is_dropped(three: Rig) -> None:
    three.says(
        ideas_text(
            idea("Test other languages.", "Only one paper says so.", 1, 1),
            idea("Nobody has studied older workers.", "Two papers hint at it.", 1, 2),
            idea("Compare trained and untrained raters.", "Two papers leave raters open.", 2, 3),
        )
    )
    body = three.ideas().json()
    assert [i["idea"] for i in body["ideas"]] == ["Compare trained and untrained raters."]
    assert body["removed"] == 2


def test_no_idea_passing_the_checks_saves_nothing_and_says_so(three: Rig) -> None:
    three.says(ideas_text(idea("Nobody has studied this.", "No research exists.", 1, 2)))
    body = three.ideas().json()
    assert body["status"] == "none" and body["ideas"] == []
    assert saved(three.supabase, "gap_ideas") == []
    assert kinds(three.supabase).count("gaps") == 1


def test_ideas_are_refused_for_a_foreign_topic_and_for_a_demo_session(three: Rig) -> None:
    assert code(three.ideas("33333333-3333-3333-3333-333333333333")) == "topic_not_found"
    three.supabase.user = Reply(200, {"id": "u", "is_anonymous": True})
    assert code(three.ideas()) == "anonymous_not_allowed"
    assert kinds(three.supabase) == []


def test_quotes_are_taken_in_turn_so_one_paper_cannot_crowd_out_the_rest(rig: Rig) -> None:
    many = [
        f"Limitation number {n} of the first paper is stated here at length." for n in range(200)
    ]
    rows = [stated_row(P1, "A", *many), stated_row(P2, "B", Q2), stated_row(P3, "C", Q3)]
    chosen = gaps.pick_quotes(rows)
    assert [c[0] for c in chosen[:3]] == [P1, P2, P3]
    assert sum(len(str(c[2]["quote"])) for c in chosen) <= gaps.IDEAS_QUOTE_CHARS

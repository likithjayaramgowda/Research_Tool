"""@-mentions on POST /api/v1/questions (slice 2.8, D37), with the same fakes as the question
tests: which ids are accepted, what the search is asked for, and which papers are left out."""

from __future__ import annotations

from typing import Any

import pytest
from fake_supabase import COLLECTION, FakeSupabase
from test_questions import AUTH, C1, C2, C3, DEMO, MODEL, P1, P2, Rig, client, code, final, hit

from app.questions import below_minimum
from app.supabase import Reply
from litlens_core.answer.settings import places_in_all, places_per_paper, source_chars_for

OTHERS = "bbbbbbbb-0000-0000-0000-000000000009"
EXTRA = [f"aaaaaaaa-0000-0000-0000-0000000001{n:02d}" for n in range(5)]


def paper(paper_id: str, title: str | None, status: str = "ready", collection: str = COLLECTION):
    return {
        "id": paper_id,
        "title": title,
        "original_filename": f"{paper_id[-4:]}.pdf",
        "status": status,
        "collection_id": collection,
    }


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    made = Rig(supabase, monkeypatch)
    supabase.papers = [
        paper(P1, "Sleep Regularity and Attention"),
        paper(P2, "Timed Light and Drift"),
        paper(OTHERS, "Someone else's paper", collection="33333333-3333-3333-3333-333333333333"),
    ]
    return made


def ask(paper_ids: list[str], scope: str = "library", question: str = "Does sleep matter?") -> Any:
    return client.post(
        "/api/v1/questions",
        headers=AUTH,
        json={"question": question, "scope": scope, "paper_ids": paper_ids},
    )


def search_body(supabase: FakeSupabase) -> dict[str, Any]:
    """What the search for the question's passages was asked."""
    (search,) = [
        c.body for c in supabase.made("POST", "/rest/v1/rpc/hybrid_search") if c.body["query_text"]
    ]
    return search


def nearest_bodies(supabase: FakeSupabase) -> list[dict[str, Any]]:
    calls = supabase.made("POST", "/rest/v1/rpc/hybrid_search")
    return [c.body for c in calls if not c.body["query_text"]]


def charged(supabase: FakeSupabase) -> bool:
    return any(
        c.body["kind"] == "question" for c in supabase.made("POST", "/rest/v1/rpc/record_usage")
    )


# ── how the places are split ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("papers", "places", "in_all"),
    [(0, None, 10), (1, None, 10), (2, 8, 16), (3, 5, 15), (4, 4, 16), (5, 3, 15)],
)
def test_a_comparison_reads_more_places_but_never_more_than_sixteen(
    papers: int, places: int | None, in_all: int
) -> None:
    assert places_per_paper(10, papers) == places
    assert places_in_all(10, papers) == in_all


@pytest.mark.parametrize(("top_n", "papers", "places"), [(5, 2, 2), (6, 3, 2), (3, 5, 1)])
def test_a_smaller_top_n_still_splits_evenly_and_reads_no_more(
    top_n: int, papers: int, places: int
) -> None:
    assert places_per_paper(top_n, papers) == places
    assert places_in_all(top_n, papers) == top_n


@pytest.mark.parametrize(("papers", "chars"), [(0, 18_000), (1, 18_000), (2, 24_000), (5, 24_000)])
def test_a_comparison_is_allowed_more_source_text(papers: int, chars: int) -> None:
    assert source_chars_for(10, 18_000, papers) == chars


def test_a_cap_already_above_the_comparison_cap_is_kept() -> None:
    assert source_chars_for(10, 30_000, 2) == 30_000
    assert source_chars_for(5, 18_000, 2) == 18_000


# ── what the search is asked for ────────────────────────────────────────────────────────────
def test_without_mentions_the_search_is_asked_exactly_as_before(rig: Rig) -> None:
    final(rig.ask())
    body = search_body(rig.supabase)
    assert "only_papers" not in body and "per_paper" not in body
    assert body["candidates"] == 20
    assert rig.supabase.made("GET", "/rest/v1/papers") == []


def test_an_empty_list_is_no_mention_at_all(rig: Rig) -> None:
    final(ask([]))
    assert "only_papers" not in search_body(rig.supabase)


def test_one_paper_gets_every_place(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.91, 1)])
    rig.provider.script[MODEL] = ["Errors rose [1]."]
    answer = final(ask([P1]))
    body = search_body(rig.supabase)
    assert (body["only_papers"], body["per_paper"], body["match_count"]) == ([P1], None, 10)
    assert body["candidates"] == 20
    assert answer["status"] == "answered" and answer["nothing_relevant_in"] == []


def test_two_papers_get_eight_each_from_a_bigger_pool(rig: Rig) -> None:
    final(ask([P2, P1]))
    body = search_body(rig.supabase)
    assert (body["only_papers"], body["per_paper"], body["candidates"]) == ([P2, P1], 8, 200)
    assert body["match_count"] == 16


def test_with_two_papers_each_ones_closest_passage_is_looked_up(rig: Rig) -> None:
    final(ask([P1, P2]))
    (nearest,) = nearest_bodies(rig.supabase)
    assert (nearest["only_papers"], nearest["per_paper"], nearest["match_count"]) == (
        [P1, P2],
        1,
        2,
    )
    assert nearest["candidates"] == 5000
    assert nearest["collection"] == COLLECTION


@pytest.mark.parametrize("named", [[], [P1]])
def test_with_fewer_than_two_papers_there_is_one_search(rig: Rig, named: list[str]) -> None:
    final(ask(named))
    assert len(rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search")) == 1


def test_a_paper_is_judged_by_its_closest_passage_not_by_the_ones_that_got_places(
    rig: Rig,
) -> None:
    """P2's passages in its places are weak, but its closest one is not: it stays."""
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.91, 1), hit(C2, P2, 0.5, 2)])
    rig.supabase.nearest = Reply(200, [hit(C1, P1, 0.91, 1), hit(C3, P2, 0.88, 2)])
    rig.provider.script[MODEL] = ["Errors rose [1]. Light helped [2]."]
    answer = final(ask([P1, P2]))
    assert answer["nothing_relevant_in"] == []
    assert answer["sources_sent"] == 2


def test_the_closest_passage_also_counts_for_the_early_refusal(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.5, 1), hit(C2, P2, 0.5, 2)])
    rig.supabase.nearest = Reply(200, [hit(C3, P1, 0.9, 1), hit(C2, P2, 0.5, 2)])
    rig.provider.script[MODEL] = ["Errors rose [1]."]
    answer = final(ask([P1, P2]))
    assert answer["status"] == "answered"
    assert [p["id"] for p in answer["nothing_relevant_in"]] == [P2]


def test_naming_a_paper_twice_counts_once(rig: Rig) -> None:
    final(ask([P1, P1.upper()]))
    assert search_body(rig.supabase)["only_papers"] == [P1]


def test_the_papers_are_looked_up_in_the_collection_being_asked(rig: Rig) -> None:
    final(ask([P1]))
    (lookup,) = rig.supabase.made("GET", "/rest/v1/papers")
    assert lookup.query["collection_id"] == f"eq.{COLLECTION}"
    assert lookup.headers["Authorization"] == "Bearer a.b.c"


# ── refusals, all before anything is charged ────────────────────────────────────────────────
def refused(rig: Rig, response: Any, status: int, expected: str) -> str:
    assert (response.status_code, code(response)) == (status, expected), response.text
    assert not charged(rig.supabase)
    assert rig.supabase.made("POST", "/rest/v1/rpc/hybrid_search") == []
    assert rig.provider.seen == [] and rig.embedder.texts == []
    return str(response.json()["detail"]["message"])


def test_more_than_five_papers_is_refused_readably(rig: Rig) -> None:
    message = refused(rig, ask([P1, *EXTRA]), 422, "too_many_papers")
    assert message == "Ask about at most 5 papers at a time."


def test_five_papers_are_allowed(rig: Rig) -> None:
    rig.supabase.papers = [paper(i, f"Paper {i}") for i in EXTRA]
    final(ask(EXTRA))
    body = search_body(rig.supabase)
    assert (body["per_paper"], body["match_count"]) == (3, 15)


@pytest.mark.parametrize("status", ["uploaded", "reading", "failed"])
def test_a_paper_that_is_not_ready_is_refused(rig: Rig, status: str) -> None:
    rig.supabase.papers.append(paper(EXTRA[0], "Still reading", status))
    message = refused(rig, ask([P1, EXTRA[0]]), 409, "paper_not_ready")
    assert "isn't ready yet" in message


@pytest.mark.parametrize(
    "paper_id",
    [OTHERS, EXTRA[4], "not-an-id", f"{P1}),or=(id.neq.x"],
    ids=["another student's", "no such paper", "not a uuid", "query injection"],
)
def test_a_paper_that_is_not_in_this_library_is_refused(rig: Rig, paper_id: str) -> None:
    message = refused(rig, ask([P1, paper_id]), 404, "paper_not_in_library")
    assert "not in this library" in message


def test_a_demo_paper_cannot_be_named_in_a_question_about_my_own_library(rig: Rig) -> None:
    rig.supabase.papers.append(paper(EXTRA[0], "A demo paper", collection=DEMO))
    refused(rig, ask([EXTRA[0]]), 404, "paper_not_in_library")


def test_my_own_paper_cannot_be_named_in_a_demo_question(rig: Rig) -> None:
    refused(rig, ask([P1], scope="demo"), 404, "paper_not_in_library")


def test_with_no_library_yet_no_paper_is_in_it(rig: Rig) -> None:
    rig.supabase.collections = []
    refused(rig, ask([P1]), 404, "paper_not_in_library")


# ── the demo ────────────────────────────────────────────────────────────────────────────────
def test_mentions_work_on_the_demo_and_skip_the_precomputed_answer(rig: Rig) -> None:
    rig.supabase.papers = [paper(P1, "A demo paper", collection=DEMO)]
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.91, 1)])
    rig.provider.script[MODEL] = ["Errors rose [1]."]
    rig.supabase.demo_answers = [
        {
            "question": "Does sleep matter?",
            "answer": [{"id": "s1", "text": "Prepared.", "citations": [C2]}],
            "model": "m",
            "prompt_version": "answer@4",
        }
    ]
    answer = final(ask([P1], scope="demo"))
    assert "precomputed" not in answer
    assert answer["sentences"][0]["text"] == "Errors rose."
    assert search_body(rig.supabase)["collection"] == DEMO
    assert charged(rig.supabase)


# ── the early refusal, per paper ────────────────────────────────────────────────────────────
def test_a_paper_with_nothing_close_enough_is_left_out_and_named(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.91, 1), hit(C2, P2, 0.5, 2)])
    rig.provider.script[MODEL] = ["Errors rose [1]."]
    answer = final(ask([P1, P2]))
    assert answer["status"] == "answered"
    assert answer["nothing_relevant_in"] == [{"id": P2, "title": "Timed Light and Drift"}]
    (request,) = rig.provider.seen
    assert "Timed Light" not in request.messages[1].content
    assert answer["sources_sent"] == 1


def test_a_weak_paper_keeps_none_of_its_passages_even_the_close_ones_of_others_stay(
    rig: Rig,
) -> None:
    """Passage numbers stay 1..n after a paper is dropped from the middle of the ranking."""
    rig.supabase.search = Reply(200, [hit(C2, P2, 0.5, 1), hit(C1, P1, 0.91, 2)])
    rig.provider.script[MODEL] = ["Errors rose [1]."]
    answer = final(ask([P1, P2]))
    assert [s["citations"] for s in answer["sentences"]] == [[C1]]


def test_when_nothing_anywhere_is_close_enough_the_model_is_not_called(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.5, 1), hit(C2, P2, 0.4, 2)])
    answer = final(ask([P1, P2]))
    assert answer["status"] == "no_evidence"
    assert rig.provider.seen == []


def test_one_named_paper_below_the_minimum_is_the_ordinary_refusal(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [hit(C1, P1, 0.5, 1)])
    assert final(ask([P1]))["status"] == "no_evidence"
    assert rig.provider.seen == []


def test_below_minimum_names_papers_with_no_passage_or_no_similarity() -> None:
    papers = [
        paper("p1", "Close"),
        paper("p2", "Exactly at the minimum"),
        paper("p3", "Keyword only"),
        paper("p4", None),
    ]
    found = [
        {"paper_id": "p1", "meaning_similarity": 0.4},
        {"paper_id": "p1", "meaning_similarity": 0.9},
        {"paper_id": "p2", "meaning_similarity": 0.85},
        {"paper_id": "p3", "meaning_similarity": None},
    ]
    assert below_minimum(found, papers, 0.85) == [
        {"id": "p3", "title": "Keyword only"},
        {"id": "p4", "title": "p4.pdf"},
    ]

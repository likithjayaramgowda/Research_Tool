"""Topics in the API (D40): uploads go into one, questions stay inside one."""

from typing import Any

import pytest
from fake_supabase import COLLECTION, DEMO_TOPIC, FakeSupabase
from fastapi.testclient import TestClient
from test_questions import AUTH, P1, Rig, code, demo_row, final, usage_calls

from app.main import app

client = TestClient(app)
MINE = "33333333-3333-3333-3333-333333333333"
OTHER = "44444444-4444-4444-4444-444444444444"
SECOND_DEMO = "55555555-5555-5555-5555-555555555555"
HIDDEN_DEMO = "66666666-6666-6666-6666-666666666666"
MISMARKED = "77777777-7777-7777-7777-777777777777"
INTENT = "/api/v1/uploads/intent"
FILE = {"file_name": "a.pdf", "size": 1000, "content_type": "application/pdf"}


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    made = Rig(supabase, monkeypatch)
    supabase.collections = [
        *supabase.collections,
        {"id": MINE},
        {"id": SECOND_DEMO, "is_demo": True, "published": True},
        {"id": HIDDEN_DEMO, "is_demo": True, "published": False},
        # A student's topic marked published. The database forbids it; the API checks too.
        {"id": MISMARKED, "published": True},
    ]
    return made


def ask(scope: str, topic: str | None, question: str = "Does sleep matter?") -> Any:
    body: dict[str, Any] = {"question": question, "scope": scope}
    if topic is not None:
        body["topic_id"] = topic
    return client.post("/api/v1/questions", headers=AUTH, json=body)


def searched(supabase: FakeSupabase) -> list[str]:
    return [c.body["collection"] for c in supabase.made("POST", "/rest/v1/rpc/hybrid_search")]


def test_an_upload_goes_into_the_chosen_topic(rig: Rig) -> None:
    assert client.post(INTENT, json={**FILE, "topic_id": MINE}, headers=AUTH).status_code == 201
    (row,) = rig.supabase.made("POST", "/rest/v1/papers")
    assert row.body["collection_id"] == MINE
    assert rig.supabase.made("POST", "/rest/v1/collections") == []


@pytest.mark.parametrize("topic", [OTHER, SECOND_DEMO, DEMO_TOPIC])
def test_an_upload_into_a_topic_that_is_not_yours_stores_nothing(rig: Rig, topic: str) -> None:
    response = client.post(INTENT, json={**FILE, "topic_id": topic}, headers=AUTH)
    assert (response.status_code, code(response)) == (404, "topic_not_found")
    assert rig.supabase.made("POST", "/rest/v1/papers") == []
    # And it does not quietly make a new topic to put the file in.
    assert rig.supabase.made("POST", "/rest/v1/collections") == []


def test_a_question_searches_only_the_chosen_topic(rig: Rig) -> None:
    final(ask("library", MINE))
    assert searched(rig.supabase) == [MINE]
    (saved, _) = rig.supabase.made("POST", "/rest/v1/messages")
    assert saved.body[0]["collection_id"] == MINE


def test_a_question_about_a_second_demo_topic_searches_it(rig: Rig) -> None:
    final(ask("demo", SECOND_DEMO))
    assert searched(rig.supabase) == [SECOND_DEMO]


def mention(paper_id: str) -> Any:
    body = {"question": "Does sleep matter?", "scope": "library", "paper_ids": [paper_id]}
    return client.post("/api/v1/questions", headers=AUTH, json={**body, "topic_id": MINE})


def test_an_at_mention_must_be_in_the_chosen_topic(rig: Rig) -> None:
    inside, elsewhere = "aaaaaaaa-0000-0000-0000-000000000071", P1
    row = {"title": "A paper", "original_filename": "a.pdf", "status": "ready"}
    rig.supabase.papers = [
        {**row, "id": inside, "collection_id": MINE},
        # The student's own paper too, but in their other topic.
        {**row, "id": elsewhere, "collection_id": COLLECTION},
    ]
    refused = mention(elsewhere)
    assert code(refused) == "paper_not_in_library"
    assert usage_calls(rig.supabase) == []
    assert mention(inside).status_code == 200
    assert searched(rig.supabase)[0] == MINE


def test_without_a_topic_the_demo_means_the_first_one(rig: Rig) -> None:
    final(ask("demo", None))
    assert searched(rig.supabase) == [DEMO_TOPIC]


@pytest.mark.parametrize(
    ("scope", "topic"),
    [
        ("library", OTHER),  # someone else's, or gone
        ("library", SECOND_DEMO),  # the demo is not part of a library
        ("library", "not-an-id"),
        ("demo", MINE),  # a student's topic is not a demo
        ("demo", MISMARKED),  # not even one that says it is published
        ("demo", HIDDEN_DEMO),  # not published yet
    ],
)
def test_a_topic_the_scope_does_not_allow_is_refused_before_any_charge(
    rig: Rig, scope: str, topic: str
) -> None:
    response = ask(scope, topic)
    assert (response.status_code, code(response)) == (404, "topic_not_found")
    assert usage_calls(rig.supabase) == []
    assert searched(rig.supabase) == []


def test_a_prepared_answer_belongs_to_its_topic(rig: Rig) -> None:
    question = "What helps shift workers?"
    rig.supabase.demo_answers = [{**demo_row(question), "collection_id": SECOND_DEMO}]
    assert final(ask("demo", SECOND_DEMO, question))["precomputed"] is True
    # The same words in another topic get a live answer, not this one.
    assert final(ask("demo", None, question)).get("precomputed") is not True
    assert len(rig.provider.seen) == 1

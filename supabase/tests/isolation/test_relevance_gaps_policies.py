"""Who may write a relevance verdict, a paper's stated gaps, and a topic's ideas (slices 3.2, 3.3).

Reading is covered table-wide (test_tables.py, test_anonymous.py). Here: the insert and update
policies, for the owner, another student, a demo session and nobody, and the demo's own rows,
for each of the three tables; and the limits the tables and the topic text carry.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from typing import Any

import ids
import pytest
from supa import Session
from test_papers import paper_row

REFUSED = (403, "42501")


def relevance(paper: str, **extra: Any) -> dict[str, Any]:
    return {
        "paper_id": paper,
        "topic": "sleep",
        "verdict": "relevant",
        "reason": "It is about sleep.",
        "citations": [],
        "model": "openai/gpt-oss-120b",
        "prompt_version": "relevance@1",
        **extra,
    }


def stated(paper: str, **extra: Any) -> dict[str, Any]:
    return {
        "paper_id": paper,
        "items": [{"quote": "a limit", "label": "x", "chunk": ids.A.chunk}],
        "model": "openai/gpt-oss-120b",
        "prompt_version": "stated-gaps@1",
        **extra,
    }


def ideas(collection: str, **extra: Any) -> dict[str, Any]:
    return {
        "collection_id": collection,
        "ideas": [],
        "paper_ids": [ids.A.paper],
        "model": "openai/gpt-oss-120b",
        "prompt_version": "gap-ideas@1",
        **extra,
    }


#: (table, builder, the column the table keys one row on, the column a vandal would change)
PAPER_KEYED = [
    ("relevance", relevance, "reason"),
    ("stated_gaps", stated, "model"),
]


@pytest.fixture
def fresh_paper(user_a: Session) -> Iterator[str]:
    """A paper of A's with no verdict or stated gaps yet, removed (with them) afterwards."""
    row = paper_row(user_a, ids.A.collection)
    assert user_a.insert("papers", row).status == 201
    yield str(row["id"])
    user_a.delete("papers", {"id": row["id"]})


@pytest.fixture
def fresh_topic(user_a: Session) -> Iterator[str]:
    """A topic of A's with no ideas yet, removed (with them) afterwards."""
    topic = str(uuid.uuid4())
    assert user_a.insert("collections", {"id": topic, "owner_id": user_a.user_id, "name": "t"})
    yield topic
    user_a.delete("collections", {"id": topic})


@pytest.mark.parametrize(("table", "build", "column"), PAPER_KEYED)
def test_the_owner_adds_then_replaces_a_row_for_their_own_paper(
    table: str,
    build: Callable[..., dict[str, Any]],
    column: str,
    fresh_paper: str,
    user_a: Session,
) -> None:
    assert user_a.insert(table, build(fresh_paper)).status == 201
    replaced = user_a.upsert(table, build(fresh_paper, **{column: "Another"}), "paper_id")
    assert replaced.status == 200
    (stored,) = user_a.select(table, {"paper_id": fresh_paper}).rows
    assert stored[column] == "Another"


@pytest.mark.parametrize(("table", "build", "column"), PAPER_KEYED)
def test_deleting_the_paper_deletes_the_row(
    table: str,
    build: Callable[..., dict[str, Any]],
    column: str,
    fresh_paper: str,
    user_a: Session,
) -> None:
    assert user_a.insert(table, build(fresh_paper)).status == 201
    assert user_a.delete("papers", {"id": fresh_paper}).affected == 1
    assert user_a.select(table, {"paper_id": fresh_paper}).rows == []


@pytest.mark.parametrize(("table", "build", "column"), PAPER_KEYED)
@pytest.mark.parametrize("paper", [ids.B.paper, ids.DEMO.paper], ids=["B's", "demo's"])
def test_the_owner_cannot_move_a_row_to_another_papers(
    table: str, build: Callable[..., dict[str, Any]], column: str, paper: str, user_a: Session
) -> None:
    key = {"id": ids.A.relevance if table == "relevance" else ids.A.stated_gap}
    result = user_a.update(table, key, {"paper_id": paper})
    assert (result.status, result.code) == REFUSED


@pytest.mark.parametrize(("table", "build", "column"), PAPER_KEYED)
@pytest.mark.parametrize("paper", [ids.A.paper, ids.DEMO.paper], ids=["A's", "demo's"])
def test_another_student_cannot_add_or_replace_a_row_there(
    table: str,
    build: Callable[..., dict[str, Any]],
    column: str,
    paper: str,
    user_b: Session,
    user_a: Session,
) -> None:
    inserted = user_b.insert(table, build(paper))
    assert (inserted.status, inserted.code) == REFUSED
    upserted = user_b.upsert(table, build(paper, **{column: "stolen"}), "paper_id")
    assert (upserted.status, upserted.code) == REFUSED
    assert all(r[column] != "stolen" for r in user_a.select(table).rows)


@pytest.mark.parametrize(("table", "build", "column"), PAPER_KEYED)
def test_another_student_and_a_demo_session_and_nobody_cannot_edit_it(
    table: str,
    build: Callable[..., dict[str, Any]],
    column: str,
    user_b: Session,
    anon: Session,
    nobody: Session,
    user_a: Session,
) -> None:
    key = {"id": ids.A.relevance if table == "relevance" else ids.A.stated_gap}
    before = user_a.select(table, key).rows
    assert user_b.update(table, key, {column: "vandal"}).affected == 0
    assert anon.update(table, key, {column: "vandal"}).affected == 0
    assert nobody.update(table, key, {column: "vandal"}).status == 401
    assert user_a.select(table, key).rows == before
    assert (
        anon.insert(table, build(ids.A.paper)).status,
        anon.insert(table, build(ids.A.paper)).code,
    ) == REFUSED
    assert nobody.insert(table, build(ids.A.paper)).status == 401


@pytest.mark.parametrize(("table", "build", "column"), PAPER_KEYED)
def test_nobody_can_write_the_demos_rows(
    table: str, build: Callable[..., dict[str, Any]], column: str, user_a: Session
) -> None:
    """The demo has no owner, so even a signed-in student reaches no policy there."""
    key = {"id": ids.DEMO.relevance if table == "relevance" else ids.DEMO.stated_gap}
    before = user_a.select(table, key).rows
    assert user_a.update(table, key, {column: "vandal"}).affected == 0
    inserted = user_a.insert(table, build(ids.DEMO.paper))
    assert (inserted.status, inserted.code) == REFUSED
    assert user_a.select(table, key).rows == before


# ── ideas: keyed by topic ───────────────────────────────────────────────────────────────────
def test_the_owner_adds_then_replaces_the_ideas_of_their_own_topic(
    fresh_topic: str, user_a: Session
) -> None:
    assert user_a.insert("gap_ideas", ideas(fresh_topic)).status == 201
    replaced = user_a.upsert("gap_ideas", ideas(fresh_topic, model="Another"), "collection_id")
    assert replaced.status == 200
    (stored,) = user_a.select("gap_ideas", {"collection_id": fresh_topic}).rows
    assert stored["model"] == "Another"


def test_deleting_the_topic_deletes_its_ideas(fresh_topic: str, user_a: Session) -> None:
    assert user_a.insert("gap_ideas", ideas(fresh_topic)).status == 201
    assert user_a.delete("collections", {"id": fresh_topic}).affected == 1
    assert user_a.select("gap_ideas", {"collection_id": fresh_topic}).rows == []


@pytest.mark.parametrize("topic", [ids.B.collection, ids.DEMO.collection], ids=["B's", "demo's"])
def test_the_owner_cannot_move_ideas_to_another_topic(topic: str, user_a: Session) -> None:
    result = user_a.update("gap_ideas", {"id": ids.A.gap_idea}, {"collection_id": topic})
    assert (result.status, result.code) == REFUSED


@pytest.mark.parametrize("topic", [ids.A.collection, ids.DEMO.collection], ids=["A's", "demo's"])
def test_others_cannot_add_or_replace_ideas_there(
    topic: str, user_b: Session, anon: Session, nobody: Session, user_a: Session
) -> None:
    for who in (user_b, anon):
        inserted = who.insert("gap_ideas", ideas(topic))
        assert (inserted.status, inserted.code) == REFUSED
        upserted = who.upsert("gap_ideas", ideas(topic, model="stolen"), "collection_id")
        assert (upserted.status, upserted.code) == REFUSED
    assert nobody.insert("gap_ideas", ideas(topic)).status == 401
    assert all(r["model"] != "stolen" for r in user_a.select("gap_ideas").rows)


def test_nobody_else_edits_a_topics_ideas(
    user_b: Session, anon: Session, nobody: Session, user_a: Session
) -> None:
    key = {"id": ids.A.gap_idea}
    before = user_a.select("gap_ideas", key).rows
    assert user_b.update("gap_ideas", key, {"model": "vandal"}).affected == 0
    assert anon.update("gap_ideas", key, {"model": "vandal"}).affected == 0
    assert nobody.update("gap_ideas", key, {"model": "vandal"}).status == 401
    assert user_a.select("gap_ideas", key).rows == before


# ── the limits the tables carry ─────────────────────────────────────────────────────────────
def test_at_most_five_gaps_and_five_ideas_are_accepted(
    fresh_paper: str, fresh_topic: str, user_a: Session
) -> None:
    six = [{"quote": "q", "label": "l", "chunk": ids.A.chunk}] * 6
    assert user_a.insert("stated_gaps", stated(fresh_paper, items=six)).status >= 400
    assert user_a.insert("gap_ideas", ideas(fresh_topic, ideas=[{}] * 6)).status >= 400
    assert user_a.insert("stated_gaps", stated(fresh_paper, items="nope")).status >= 400


def test_the_topic_text_and_a_verdicts_reason_have_a_length_limit(
    fresh_paper: str, user_a: Session
) -> None:
    long_topic = user_a.update(
        "collections", {"id": ids.A.collection}, {"research_topic": "x" * 501}
    )
    assert long_topic.status >= 400
    ok = user_a.update("collections", {"id": ids.A.collection}, {"research_topic": "x" * 500})
    assert ok.affected == 1
    user_a.update("collections", {"id": ids.A.collection}, {"research_topic": None})
    assert user_a.insert("relevance", relevance(fresh_paper, reason="x" * 601)).status >= 400
    assert user_a.insert("relevance", relevance(fresh_paper, topic="x" * 501)).status >= 400
    assert user_a.insert("relevance", relevance(fresh_paper, verdict="maybe")).status >= 400

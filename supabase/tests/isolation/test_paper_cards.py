"""Who may write a paper card (D43): the owner of the paper, with their own token, and nobody else.

Reading is covered table-wide (test_tables.py, test_anonymous.py). Here: the new insert and update
policies, for the owner, another student, a demo session, and nobody; and the demo's own card.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import ids
import pytest
from supa import Session
from test_papers import paper_row

REFUSED = (403, "42501")


def card(paper: str, **extra: Any) -> dict[str, Any]:
    return {
        "paper_id": paper,
        "question": "What helps?",
        "model": "openai/gpt-oss-120b",
        "prompt_version": "card@1",
        "citations": {"question": [{"text": "What helps?", "chunks": [ids.A.chunk]}]},
        **extra,
    }


@pytest.fixture
def fresh_paper(user_a: Session) -> Iterator[str]:
    """A paper of A's with no card yet, removed (with its card) afterwards."""
    row = paper_row(user_a, ids.A.collection)
    assert user_a.insert("papers", row).status == 201
    yield str(row["id"])
    user_a.delete("papers", {"id": row["id"]})


def test_the_owner_adds_then_replaces_the_card_of_their_own_paper(
    fresh_paper: str, user_a: Session
) -> None:
    assert user_a.insert("paper_cards", card(fresh_paper)).status == 201
    replaced = user_a.upsert("paper_cards", card(fresh_paper, question="Another?"), "paper_id")
    assert replaced.status == 200  # an update of the row that was there
    (stored,) = user_a.select("paper_cards", {"paper_id": fresh_paper}).rows
    assert stored["question"] == "Another?"


def test_the_owner_updates_the_card_of_their_own_paper(user_a: Session) -> None:
    key = {"id": ids.A.paper_card}
    assert user_a.update("paper_cards", key, {"question": "edited"}).affected == 1
    (stored,) = user_a.select("paper_cards", key).rows
    assert stored["question"] == "edited"


def test_deleting_the_paper_deletes_its_card(fresh_paper: str, user_a: Session) -> None:
    assert user_a.insert("paper_cards", card(fresh_paper)).status == 201
    assert user_a.delete("papers", {"id": fresh_paper}).affected == 1
    assert user_a.select("paper_cards", {"paper_id": fresh_paper}).rows == []


@pytest.mark.parametrize("paper", [ids.B.paper, ids.DEMO.paper], ids=["B's", "demo's"])
def test_the_owner_cannot_move_a_card_to_another_papers(paper: str, user_a: Session) -> None:
    """The demo's paper matters: everyone can read it, so only the update's own check refuses."""
    result = user_a.update("paper_cards", {"id": ids.A.paper_card}, {"paper_id": paper})
    assert (result.status, result.code) == REFUSED


@pytest.mark.parametrize("paper", [ids.A.paper, ids.DEMO.paper], ids=["A's", "demo's"])
def test_another_student_cannot_add_or_replace_a_card_there(
    paper: str, user_b: Session, user_a: Session
) -> None:
    inserted = user_b.insert("paper_cards", card(paper))
    assert (inserted.status, inserted.code) == REFUSED
    upserted = user_b.upsert("paper_cards", card(paper, question="stolen"), "paper_id")
    assert (upserted.status, upserted.code) == REFUSED
    assert all(r["question"] != "stolen" for r in user_a.select("paper_cards").rows)


def test_another_student_cannot_edit_a_card(user_b: Session, user_a: Session) -> None:
    key = {"id": ids.A.paper_card}
    before = user_a.select("paper_cards", key).rows
    assert user_b.update("paper_cards", key, {"question": "vandal"}).affected == 0
    assert user_a.select("paper_cards", key).rows == before


def test_nobody_can_write_the_demos_cards(user_a: Session) -> None:
    """The demo has no owner, so even a signed-in student reaches no policy there."""
    key = {"id": ids.DEMO.paper_card}
    before = user_a.select("paper_cards", key).rows
    assert user_a.update("paper_cards", key, {"question": "vandal"}).affected == 0
    inserted = user_a.insert("paper_cards", card(ids.DEMO.paper))
    assert (inserted.status, inserted.code) == REFUSED
    assert user_a.select("paper_cards", key).rows == before


@pytest.mark.parametrize("paper", [ids.A.paper, ids.DEMO.paper], ids=["A's", "demo's"])
def test_a_demo_session_cannot_write_a_card(paper: str, anon: Session) -> None:
    inserted = anon.insert("paper_cards", card(paper))
    assert (inserted.status, inserted.code) == REFUSED
    key = {"paper_id": paper}
    assert anon.update("paper_cards", key, {"question": "vandal"}).affected == 0
    assert all(r["question"] != "vandal" for r in anon.select("paper_cards").rows)


def test_no_session_cannot_write_a_card(nobody: Session) -> None:
    assert nobody.insert("paper_cards", card(ids.A.paper)).status == 401
    assert nobody.update("paper_cards", {"paper_id": ids.A.paper}, {"question": "x"}).status == 401

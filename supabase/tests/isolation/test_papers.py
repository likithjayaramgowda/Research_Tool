"""The papers table (D31): Likith's hand-written policy, plus the guard on new rows.

Three callers: the owner, another signed-in user, and an anonymous demo session. Cross-user and
demo isolation for select, update and delete is also covered table-wide in test_tables.py and
test_anonymous.py, which include papers.

Refusals look two ways. RLS filters rows, so a change to a row you may not touch "succeeds" with
zero rows affected. A column you may not write, or a new row that breaks a rule, is an error:
403 with Postgres code 42501.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import ids
import pytest
from supa import Session

REFUSED = (403, "42501")


def paper_row(session: Session, collection: str, **extra: Any) -> dict[str, Any]:
    """A row the upload flow would create for this caller: waiting, in the caller's folder."""
    paper = str(uuid.uuid4())
    return {
        "id": paper,
        "collection_id": collection,
        "storage_path": f"{session.user_id}/{paper}.pdf",
        "original_filename": "new.pdf",
        "file_size_bytes": 1000,
        **extra,
    }


@pytest.fixture
def own_paper(user_a: Session) -> Iterator[dict[str, str]]:
    """A paper of A's that this test may change, removed afterwards."""
    row = paper_row(user_a, ids.A.collection)
    assert user_a.insert("papers", row).status == 201
    yield {"id": row["id"]}
    user_a.delete("papers", {"id": row["id"]})


def _only(session: Session, key: dict[str, str]) -> dict[str, Any]:
    (row,) = session.select("papers", key).rows
    return row


# ── see ────────────────────────────────────────────────────────────────────────────────────
def test_owner_sees_own_paper(user_a: Session) -> None:
    assert len(user_a.select("papers", {"id": ids.A.paper}).rows) == 1


@pytest.mark.parametrize("who", ["user_a", "user_b", "anon"])
def test_every_session_sees_the_demo_papers(who: str, request: pytest.FixtureRequest) -> None:
    """D21 and D31: signed-in users keep seeing the demo after upgrading from it."""
    session: Session = request.getfixturevalue(who)
    assert len(session.select("papers", {"id": ids.DEMO.paper}).rows) == 1


@pytest.mark.parametrize("who", ["user_b", "anon"])
def test_nobody_else_sees_a_users_paper(who: str, request: pytest.FixtureRequest) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.select("papers", {"id": ids.A.paper}).rows == []
    assert ids.A.paper not in {row["id"] for row in session.select("papers").rows}


def test_anonymous_sees_nothing_but_the_demo(anon: Session) -> None:
    rows = anon.select("papers").rows
    assert {row["collection_id"] for row in rows} == {ids.DEMO_COLLECTION}


def test_no_session_cannot_reach_papers(nobody: Session) -> None:
    assert nobody.select("papers").status == 401


# ── add ────────────────────────────────────────────────────────────────────────────────────
def test_owner_adds_a_paper_to_own_collection(user_a: Session) -> None:
    row = paper_row(user_a, ids.A.collection)
    assert user_a.insert("papers", row).status == 201
    stored = _only(user_a, {"id": row["id"]})
    assert (stored["status"], stored["progress"]) == ("uploading", 0)
    assert user_a.delete("papers", {"id": row["id"]}).affected == 1


@pytest.mark.parametrize(
    ("who", "collection"),
    [
        ("user_b", ids.A.collection),
        ("user_a", ids.B.collection),
        ("user_a", ids.DEMO_COLLECTION),
        ("anon", ids.A.collection),
        ("anon", ids.DEMO_COLLECTION),
    ],
    ids=["B-into-A", "A-into-B", "user-into-demo", "anon-into-A", "anon-into-demo"],
)
def test_papers_cannot_be_added_elsewhere(
    who: str, collection: str, request: pytest.FixtureRequest
) -> None:
    session: Session = request.getfixturevalue(who)
    row = paper_row(session, collection)
    result = session.insert("papers", row)
    assert (result.status, result.code) == REFUSED


@pytest.mark.parametrize(
    "forged",
    [
        {"status": "ready"},
        {"status": "reading"},
        {"progress": 100},
        {"error": "made up"},
        {"page_count": 3},
        {"storage_path": f"{ids.B_USER}/stolen.pdf"},
        {"storage_path": "demo/stolen.pdf"},
    ],
    ids=["ready", "reading", "progress", "error", "pages", "others-path", "demo-path"],
)
def test_a_new_paper_cannot_claim_to_be_processed_or_point_elsewhere(
    forged: dict[str, Any], user_a: Session
) -> None:
    """The restrictive guard: system-written fields stay system-written on INSERT too (D31)."""
    result = user_a.insert("papers", paper_row(user_a, ids.A.collection, **forged))
    assert (result.status, result.code) == REFUSED


def test_a_path_must_be_named_after_its_own_paper(user_a: Session) -> None:
    """In the caller's folder is not enough: it must be this row's file, not another one's."""
    row = paper_row(user_a, ids.A.collection)
    row["storage_path"] = f"{user_a.user_id}/{uuid.uuid4()}.pdf"
    result = user_a.insert("papers", row)
    assert (result.status, result.code) == REFUSED


# ── delete ─────────────────────────────────────────────────────────────────────────────────
def test_owner_deletes_own_paper(user_a: Session, own_paper: dict[str, str]) -> None:
    assert user_a.delete("papers", own_paper).affected == 1
    assert user_a.select("papers", own_paper).rows == []


@pytest.mark.parametrize("who", ["user_b", "anon"])
def test_nobody_else_deletes_a_users_paper(
    who: str, request: pytest.FixtureRequest, user_a: Session, own_paper: dict[str, str]
) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.delete("papers", own_paper).affected == 0
    assert len(user_a.select("papers", own_paper).rows) == 1


@pytest.mark.parametrize("who", ["user_a", "user_b", "anon"])
def test_nobody_deletes_a_demo_paper(who: str, request: pytest.FixtureRequest) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.delete("papers", {"id": ids.DEMO.paper}).affected == 0
    assert len(session.select("papers", {"id": ids.DEMO.paper}).rows) == 1


# ── change ─────────────────────────────────────────────────────────────────────────────────
def test_owner_changes_own_title(user_a: Session, own_paper: dict[str, str]) -> None:
    assert user_a.update("papers", own_paper, {"title": "A better title"}).affected == 1
    assert _only(user_a, own_paper)["title"] == "A better title"


@pytest.mark.parametrize(
    "change",
    [
        {"status": "ready"},
        {"status": "reading"},
        {"status": "failed"},
        {"status": "uploaded"},  # allowed only once the file is there: see test_upload_api.py
        {"progress": 100},
        {"storage_path": f"{ids.B_USER}/stolen.pdf"},
        {"collection_id": ids.A.collection},
        {"collection_id": ids.B.collection},
        {"file_size_bytes": 1},
        {"original_filename": "other.pdf"},
        {"error": "made up"},
        {"title": "fine", "status": "ready"},
    ],
    ids=[
        "ready",
        "reading",
        "failed",
        "uploaded-without-file",
        "progress",
        "path",
        "collection-own",
        "collection-B",
        "size",
        "filename",
        "error",
        "title-plus-status",
    ],
)
def test_owner_cannot_change_system_columns(
    change: dict[str, Any], user_a: Session, own_paper: dict[str, str]
) -> None:
    before = _only(user_a, own_paper)
    result = user_a.update("papers", own_paper, change)
    assert (result.status, result.code) == REFUSED
    assert _only(user_a, own_paper) == before


@pytest.mark.parametrize("who", ["user_b", "anon"])
def test_nobody_else_changes_a_users_title(
    who: str, request: pytest.FixtureRequest, user_a: Session, own_paper: dict[str, str]
) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.update("papers", own_paper, {"title": "defaced"}).affected == 0
    assert _only(user_a, own_paper)["title"] is None


@pytest.mark.parametrize("who", ["user_a", "user_b", "anon"])
def test_nobody_changes_a_demo_paper(who: str, request: pytest.FixtureRequest) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.update("papers", {"id": ids.DEMO.paper}, {"title": "defaced"}).affected == 0
    assert _only(session, {"id": ids.DEMO.paper})["title"] == "Demo paper"

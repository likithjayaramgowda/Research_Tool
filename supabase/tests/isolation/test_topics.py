"""Topics (D40) through PostgREST with real tokens: who may write what, and the limit of 10."""

from __future__ import annotations

import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import ids
import pytest
from supa import Session


def create(user: Session, name: str, topic: str | None = None) -> tuple[int, str | None]:
    row = {"id": topic or str(uuid.uuid4()), "owner_id": user.user_id, "name": name}
    result = user.insert("collections", row)
    return result.status, result.code


def names(user: Session, topic: str) -> list[str]:
    return [str(r["name"]) for r in user.select("collections", {"id": topic}).rows]


def test_a_student_creates_renames_and_deletes_a_topic(make_user: Callable[[], Session]) -> None:
    user = make_user()
    topic = str(uuid.uuid4())
    assert create(user, "Sleep", topic)[0] == 201
    assert user.update("collections", {"id": topic}, {"name": "Memory"}).affected == 1
    assert names(user, topic) == ["Memory"]
    assert user.delete("collections", {"id": topic}).affected == 1
    assert names(user, topic) == []


@pytest.mark.parametrize(
    "change",
    [
        {"owner_id": ids.B_USER},
        {"is_demo": True},
        {"published": True},
        {"slug": "mine"},
        {"position": 5},
        {"research_topic": "x"},
        {"created_at": "2020-01-01T00:00:00Z"},
    ],
    ids=lambda change: next(iter(change)),
)
def test_the_name_is_the_only_column_a_student_changes(
    change: dict[str, object], make_user: Callable[[], Session]
) -> None:
    user = make_user()
    topic = str(uuid.uuid4())
    assert create(user, "Mine", topic)[0] == 201
    result = user.update("collections", {"id": topic}, change)
    assert (result.status, result.code) == (403, "42501")


@pytest.mark.parametrize(
    "extra",
    [{"is_demo": True}, {"published": True}, {"slug": "mine"}, {"research_topic": "x"}],
    ids=lambda extra: next(iter(extra)),
)
def test_creating_a_topic_sets_no_other_column(
    extra: dict[str, object], make_user: Callable[[], Session]
) -> None:
    user = make_user()
    result = user.insert("collections", {"owner_id": user.user_id, "name": "x", **extra})
    assert (result.status, result.code) == (403, "42501")


def test_another_student_cannot_see_rename_or_delete_it(user_a: Session, user_b: Session) -> None:
    assert user_b.select("collections", {"id": ids.A.collection}).rows == []
    assert user_b.update("collections", {"id": ids.A.collection}, {"name": "Taken"}).affected == 0
    assert user_b.delete("collections", {"id": ids.A.collection}).affected == 0
    assert len(names(user_a, ids.A.collection)) == 1


def test_another_student_cannot_delete_or_rename_an_empty_topic(
    make_user: Callable[[], Session],
) -> None:
    # A new, empty topic: nothing else about it (papers, other rows) could be what stops them.
    owner, other = make_user(), make_user()
    topic = str(uuid.uuid4())
    assert create(owner, "Private", topic)[0] == 201
    assert other.delete("collections", {"id": topic}).affected == 0
    assert other.update("collections", {"id": topic}, {"name": "Taken"}).affected == 0
    assert names(owner, topic) == ["Private"]


def test_an_anonymous_session_writes_no_topic(anon: Session, user_a: Session) -> None:
    assert create(anon, "Anon")[0] == 403
    for topic in (ids.A.collection, ids.DEMO_COLLECTION):
        assert anon.update("collections", {"id": topic}, {"name": "Taken"}).affected == 0
        assert anon.delete("collections", {"id": topic}).affected == 0
    assert len(names(user_a, ids.A.collection)) == 1
    assert names(anon, ids.DEMO_COLLECTION) == ["RAG and LLM evaluation"]


def test_an_eleventh_topic_is_refused_even_when_many_arrive_at_once(
    make_user: Callable[[], Session],
) -> None:
    user = make_user()
    for number in range(8):
        assert create(user, f"T{number}")[0] == 201

    def one_more(number: int) -> tuple[int, str | None]:
        return create(user, f"R{number}")

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(one_more, range(6)))
    assert sorted(status for status, _ in results) == [201, 201, 409, 409, 409, 409]
    assert len(user.select("collections", {"owner_id": user.user_id}).rows) == 10

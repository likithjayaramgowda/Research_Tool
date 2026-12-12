"""Delete my account against local Supabase: real Auth, real Storage, real database.

It only ever reaches this machine (`local_target`).
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from student import Student
from test_cleanup_local import DEMO, exists, sql

import pdfs
from litlens_worker.deletion import DeletionStore, delete_requested
from litlens_worker.pipeline import Pipeline
from litlens_worker.store import StoreError, SupabaseStore


def owned(user: str) -> dict[str, int]:
    """How much of each kind of thing is stored for this user."""
    mine = f"(select id from public.collections where owner_id = '{user}')"
    papers = f"(select id from public.papers where collection_id in {mine})"
    queries = {
        "profile": f"select count(*) from public.profiles where id = '{user}'",
        "topics": f"select count(*) from public.collections where owner_id = '{user}'",
        "papers": f"select count(*) from public.papers where collection_id in {mine}",
        "chunks": f"select count(*) from public.chunks where paper_id in {papers}",
        "messages": f"select count(*) from public.messages where collection_id in {mine}",
        "usage": f"select count(*) from public.usage_daily where user_id = '{user}'",
        "files": f"select count(*) from storage.objects where name like '{user}/%'",
        "month": f"select count(*) from private.parse_student_month where user_id = '{user}'",
        "request": f"select count(*) from private.account_deletions where user_id = '{user}'",
    }
    return {name: int(sql(query)) for name, query in queries.items()}


def demo_state() -> str:
    return sql(
        "select (select count(*) from public.collections where is_demo), "
        f"(select count(*) from public.papers where collection_id = '{DEMO}'), "
        "(select count(*) from storage.objects where name like 'demo/%'), "
        "(select count(*) from public.demo_answers)"
    )


class FailsOnce(DeletionStore):
    """Stops after the rows are gone, before the files are: a half-finished deletion."""

    broken = True

    def remove_files(self, paths: list[str]) -> int:
        if self.broken:
            self.broken = False
            raise StoreError("removing files: status 503")
        return super().remove_files(paths)


def ask_to_go(student: Student) -> None:
    response = student.api.post(
        "/api/v1/account/delete",
        json={"confirm": "delete my account"},
        headers={"Authorization": f"Bearer {student.session.access_token}"},
    )
    assert response.status_code == 202, response.text


@pytest.mark.parametrize("half_finished", [False, True])
def test_one_students_account_goes_completely_and_nothing_else_does(
    make_student: Callable[[], Student],
    worker: tuple[SupabaseStore, Pipeline],
    half_finished: bool,
) -> None:
    store, pipeline = worker
    leaving, staying = make_student(), make_student()
    for student in (leaving, staying):
        paper = student.upload(pdfs.normal())
        assert pipeline.process(paper, last_attempt=True).result == "ready"
        user = student.session.user_id
        sql(
            "insert into public.messages (collection_id, role, content) "
            f"select id, 'user', 'a saved question' from public.collections where owner_id='{user}'"
        )
        sql(f"insert into public.usage_daily (user_id, day) values ('{user}', current_date - 1)")

    gone, kept = leaving.session.user_id, staying.session.user_id
    before_kept, before_demo = owned(kept), demo_state()
    assert all(owned(gone)[key] > 0 for key in owned(gone) if key != "request")

    ask_to_go(leaving)
    assert owned(gone)["request"] == 1

    if half_finished:
        stopped = FailsOnce(store.http)
        assert delete_requested(stopped)["failed"] == 1
        left = owned(gone)
        assert (left["papers"], left["chunks"], left["messages"]) == (0, 0, 0)
        assert left["files"] == 1 and left["request"] == 1 and exists(gone)
        assert delete_requested(stopped)["accounts"] == 1
    else:
        assert delete_requested(DeletionStore(store.http))["failed"] == 0

    assert not exists(gone)
    assert owned(gone) == dict.fromkeys(owned(gone), 0)
    assert owned(kept) == before_kept
    assert demo_state() == before_demo
    # Nothing left to do.
    assert DeletionStore(store.http).pending().count(gone) == 0

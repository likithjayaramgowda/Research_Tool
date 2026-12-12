"""Delete my account against local Supabase: real Auth, real Storage, real database.

It only ever reaches this machine (`local_target`).
"""

from __future__ import annotations

from collections.abc import Callable

import httpx2
import ids
import pytest
from student import Student
from supa import Settings, jwt_claims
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


def auth_token(settings: Settings, grant: str, body: dict[str, object]) -> dict[str, str]:
    response = httpx2.post(
        f"{settings.url}/auth/v1/token?grant_type={grant}",
        headers={"apikey": settings.anon_key},
        json=body,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_a_sign_in_older_than_15_minutes_must_be_repeated(
    make_student: Callable[[], Student], settings: Settings
) -> None:
    """Real Auth: the token's sign-in time survives a refresh, and signing in again renews it."""
    student = make_student()
    user = student.session.user_id
    email = sql(f"select email from auth.users where id = '{user}'")
    password: dict[str, object] = {
        "email": email,
        "password": ids.PASSWORD,
        "gotrue_meta_security": {"captcha_token": "XXXX.DUMMY.TOKEN.XXXX"},
    }
    signed = auth_token(settings, "password", password)
    sql(
        "update auth.mfa_amr_claims set created_at = now() - interval '16 minutes', "
        "updated_at = now() - interval '16 minutes' where session_id = "
        f"'{jwt_claims(str(signed['access_token']))['session_id']}'"
    )
    renewed = auth_token(settings, "refresh_token", {"refresh_token": signed["refresh_token"]})

    def ask(token: str) -> tuple[int, str | None]:
        response = student.api.post(
            "/api/v1/account/delete",
            json={"confirm": "delete my account"},
            headers={"Authorization": f"Bearer {token}"},
        )
        answer: dict[str, dict[str, str]] = response.json()
        return response.status_code, answer.get("detail", {}).get("code")

    assert ask(renewed["access_token"]) == (403, "sign_in_again")
    assert owned(user)["request"] == 0
    # Signing in again is enough.
    assert ask(auth_token(settings, "password", password)["access_token"]) == (202, None)
    assert owned(user)["request"] == 1

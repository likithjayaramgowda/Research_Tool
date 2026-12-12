"""POST /api/v1/account/delete: who may ask, what the database is told, and the poke."""

from __future__ import annotations

import os
from collections.abc import Mapping

import pytest
from fake_supabase import FakeSupabase
from fastapi.testclient import TestClient

from app import account, wake
from app.main import app
from app.supabase import Reply

ASK = "/api/v1/account/delete"
RPC = "/rest/v1/rpc/request_account_deletion"
HEADERS = {"Authorization": "Bearer a.student.token"}


@pytest.fixture
def pokes(monkeypatch: pytest.MonkeyPatch) -> list[Mapping[str, str]]:
    made: list[Mapping[str, str]] = []

    def start(environ: Mapping[str, str]) -> wake.Poked:
        made.append(environ)
        return "woken"

    monkeypatch.setattr(wake, "start_deletion", start)
    return made


def ask(confirm: str = "delete my account", headers: dict[str, str] = HEADERS):
    return TestClient(app).post(ASK, json={"confirm": confirm}, headers=headers)


def test_the_request_is_recorded_with_no_user_id_then_the_worker_is_poked(
    supabase: FakeSupabase, pokes: list[Mapping[str, str]]
) -> None:
    response = ask()
    assert response.status_code == 202 and response.json() == {"started": True}
    (call,) = supabase.made("POST", RPC)
    assert call.body == {}
    assert call.headers["Authorization"] == "Bearer a.student.token"
    assert pokes == [os.environ]


@pytest.mark.parametrize("typed", ["Delete my account", "  delete my account  "])
def test_a_capital_or_a_stray_space_is_accepted(
    supabase: FakeSupabase, pokes: list[Mapping[str, str]], typed: str
) -> None:
    assert ask(typed).status_code == 202


@pytest.mark.parametrize("typed", ["", "delete", "delete my accounts", "yes"])
def test_without_the_words_nothing_happens(
    supabase: FakeSupabase, pokes: list[Mapping[str, str]], typed: str
) -> None:
    response = ask(typed)
    assert response.json()["detail"]["code"] == "confirmation_needed"
    assert not supabase.made("POST", RPC) and not pokes


@pytest.mark.parametrize(
    ("headers", "anonymous", "status"),
    [({}, False, 401), (HEADERS, True, 403)],
)
def test_only_a_signed_in_student_may_ask(
    supabase: FakeSupabase,
    pokes: list[Mapping[str, str]],
    headers: dict[str, str],
    anonymous: bool,
    status: int,
) -> None:
    supabase.user = Reply(200, {"id": "u", "is_anonymous": anonymous})
    assert ask(headers=headers).status_code == status
    assert not supabase.made("POST", RPC) and not pokes


def test_a_request_the_database_refuses_is_not_reported_as_made(
    supabase: FakeSupabase, pokes: list[Mapping[str, str]]
) -> None:
    supabase.deletion = Reply(500)
    assert ask().status_code == 502
    assert not pokes


def test_a_worker_that_could_not_start_is_said_so(
    supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    def paused(_environ: Mapping[str, str]) -> wake.Poked:
        return "paused"

    monkeypatch.setattr(wake, "start_deletion", paused)
    assert ask().json() == {"started": False}


def test_the_words_are_the_ones_the_web_app_asks_for() -> None:
    web = account.__file__.split("/api/")[0] + "/apps/web/src/lib/account/delete.ts"
    with open(web) as source:
        assert f'"{account.CONFIRMATION}"' in source.read()


@pytest.mark.parametrize(
    ("reply", "status", "code"),
    [
        (Reply(403, {"code": "PT403", "message": "sign_in_again"}), 403, "sign_in_again"),
        (Reply(403, {"code": "42501", "message": "no"}), 502, "supabase_unavailable"),
    ],
)
def test_an_old_sign_in_is_told_apart_from_a_fault(
    supabase: FakeSupabase,
    pokes: list[Mapping[str, str]],
    reply: Reply,
    status: int,
    code: str,
) -> None:
    supabase.deletion = reply
    response = ask()
    assert (response.status_code, response.json()["detail"]["code"]) == (status, code)
    assert not pokes

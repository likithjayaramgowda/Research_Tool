"""Delete my account through PostgREST with real tokens: who may ask, and for whom.

Only accounts made here are ever asked for: a request left behind is carried out by the next
worker run on this machine.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from supa import Session


def test_a_student_may_ask_for_their_own_account_twice_if_they_like(
    make_user: Callable[[], Session],
) -> None:
    user = make_user()
    for _ in range(2):
        assert user.rpc("request_account_deletion", {}).status in (200, 204)


@pytest.mark.parametrize("name", ["user_id", "uid", "caller", "p_user_id"])
def test_no_account_can_be_named(make_user: Callable[[], Session], name: str) -> None:
    asking, other = make_user(), make_user()
    result = asking.rpc("request_account_deletion", {name: other.user_id})
    assert result.status == 404  # there is no function that takes it


def test_a_demo_session_is_refused(anon: Session) -> None:
    result = anon.rpc("request_account_deletion", {})
    assert result.status == 403 and result.code == "42501"


def test_no_session_is_refused(nobody: Session) -> None:
    assert nobody.rpc("request_account_deletion", {}).status in (401, 403)


def test_no_session_lists_who_is_leaving(
    make_user: Callable[[], Session], anon: Session, nobody: Session
) -> None:
    for session in (make_user(), anon, nobody):
        assert session.rpc("pending_account_deletions", {}).status in (401, 403)

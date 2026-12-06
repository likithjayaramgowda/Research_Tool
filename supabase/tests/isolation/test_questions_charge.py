"""The questions endpoint's charge step against a real local Supabase.

api/tests uses a pretend Supabase, and once believed a spent allowance arrived as
`{"message": "allowance_spent"}`. The real function answers `{"code": "allowance_spent",
"message": "TODO(copy)"}`, and the first browser run of slice 2.3 found the mismatch. These tests
send real refusals through the real API code so that cannot happen again. No model is called:
a refused charge stops everything after it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from supa import Session, Settings

from app.main import app

#: A signed-in student's daily question allowance (D24).
DAILY_QUESTIONS = 10


@pytest.fixture
def api(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", settings.url)
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", settings.anon_key)
    # The "is the AI configured" check comes before the charge. The key is never used: every
    # request below is refused at the charge.
    monkeypatch.setenv("GROQ_API_KEY", "gsk_not_a_real_key")
    monkeypatch.setattr("app.llm._client", None)
    return TestClient(app)


def ask(api: TestClient, session: Session, scope: str) -> tuple[int, dict[str, Any]]:
    response = api.post(
        "/api/v1/questions",
        json={"question": "Does it work?", "scope": scope},
        headers={"Authorization": f"Bearer {session.access_token}"},
    )
    return response.status_code, response.json()


def test_a_student_with_no_questions_left_gets_allowance_spent(
    api: TestClient, make_user: Callable[[], Session]
) -> None:
    student = make_user()
    for _ in range(DAILY_QUESTIONS):
        assert student.rpc("record_usage", {"kind": "question"}).status == 200
    status, body = ask(api, student, "library")
    assert (status, body["detail"]["code"]) == (429, "allowance_spent")


def test_an_anonymous_visitor_with_no_live_questions_gets_allowance_spent_not_a_502(
    api: TestClient, make_anon: Callable[[], Session]
) -> None:
    visitor = make_anon()
    # Spend the visitor's small allowance, however many that is.
    for _ in range(DAILY_QUESTIONS):
        if visitor.rpc("record_usage", {"kind": "question"}).status != 200:
            break
    status, body = ask(api, visitor, "demo")
    assert (status, body["detail"]["code"]) == (429, "allowance_spent")


def test_a_session_that_is_not_valid_is_refused_before_any_charge(api: TestClient) -> None:
    response = api.post(
        "/api/v1/questions",
        json={"question": "Does it work?", "scope": "library"},
        headers={"Authorization": "Bearer not.a.token"},
    )
    assert (response.status_code, response.json()["detail"]["code"]) == (401, "not_signed_in")

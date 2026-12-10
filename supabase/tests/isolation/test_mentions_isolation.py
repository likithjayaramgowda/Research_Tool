"""@-mentions (slice 2.8, D37) against a real local Supabase, with real sessions: naming a paper
that is not yours gets you nothing, from the API or from the search function.

No model and no embedder is reached: the API refuses these before it charges anything.
"""

from __future__ import annotations

from typing import Any

import ids
import pytest
from fastapi.testclient import TestClient
from supa import Session, Settings

from app.main import app

#: The seed's embedding, in pgvector's text form: 1 followed by 383 zeros.
QUERY = "[" + ",".join(["1"] + ["0"] * 383) + "]"


@pytest.fixture
def api(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", settings.url)
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", settings.anon_key)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_not_a_real_key")
    monkeypatch.setattr("app.llm._client", None)
    return TestClient(app)


def ask(api: TestClient, session: Session, scope: str, paper_ids: list[str]) -> tuple[int, str]:
    response = api.post(
        "/api/v1/questions",
        json={"question": "Does it work?", "scope": scope, "paper_ids": paper_ids},
        headers={"Authorization": f"Bearer {session.access_token}"},
    )
    return response.status_code, str(response.json()["detail"]["code"])


NOT_THERE = (404, "paper_not_in_library")


@pytest.mark.parametrize("scope", ["library", "demo"])
def test_another_students_paper_is_refused(api: TestClient, user_b: Session, scope: str) -> None:
    assert ask(api, user_b, scope, [ids.A.paper]) == NOT_THERE


def test_it_is_refused_beside_a_paper_of_my_own(api: TestClient, user_b: Session) -> None:
    assert ask(api, user_b, "library", [ids.B.paper, ids.A.paper]) == NOT_THERE


def test_a_visitor_cannot_name_a_students_paper(api: TestClient, anon: Session) -> None:
    assert ask(api, anon, "demo", [ids.A.paper]) == NOT_THERE


def test_a_demo_paper_is_not_part_of_my_library(api: TestClient, user_a: Session) -> None:
    # RLS lets A read it, so only the API's collection check refuses it.
    assert user_a.select("papers", {"id": ids.DEMO.paper}).rows
    assert ask(api, user_a, "library", [ids.DEMO.paper]) == NOT_THERE


def search(session: Session, collection: str, only: list[str]) -> tuple[int, list[Any]]:
    result = session.rpc(
        "hybrid_search",
        {
            "query_text": "chunk",
            "query_embedding": QUERY,
            "collection": collection,
            "only_papers": only,
            "per_paper": 5,
        },
    )
    return result.status, [row["chunk_id"] for row in result.rows]


def test_the_search_finds_a_named_paper_of_my_own(user_a: Session) -> None:
    assert search(user_a, ids.A.collection, [ids.A.paper]) == (200, [ids.A.chunk])


def test_the_search_finds_nothing_for_someone_elses_paper(user_b: Session, anon: Session) -> None:
    for session in (user_b, anon):
        assert search(session, ids.A.collection, [ids.A.paper]) == (200, [])
        assert search(session, ids.A.collection, [ids.A.paper, ids.B.paper]) == (200, [])


def test_the_bare_anon_key_may_not_call_it_with_a_filter(nobody: Session) -> None:
    status, found = search(nobody, ids.DEMO.collection, [ids.DEMO.paper])
    assert status in (401, 403) and found == []

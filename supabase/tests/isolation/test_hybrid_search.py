"""Slice 2.1 (D34): hybrid_search through PostgREST with real tokens, the way the API calls it.

The search logic itself (ranking, the four exclusions, the empty-keyword case, security invoker)
is proven inside the database in supabase/tests/database/hybrid_search.test.sql. What only this
suite can show is the wiring: that a real session's JWT reaches the function, that a vector sent
as text is accepted, and that the bare anon key and other students are kept out.

The seed gives every seeded chunk the same embedding (the first unit vector), so the query below
matches each chunk exactly.
"""

from __future__ import annotations

import ids
from supa import Session

#: The seed's embedding, in pgvector's text form: 1 followed by 383 zeros.
QUERY = "[" + ",".join(["1"] + ["0"] * 383) + "]"


def search(session: Session, collection: str, text: str = "chunk") -> tuple[int, list[str]]:
    result = session.rpc(
        "hybrid_search",
        {"query_text": text, "query_embedding": QUERY, "collection": collection},
    )
    return result.status, [str(row["chunk_id"]) for row in result.rows]


def test_a_student_finds_their_own_chunk(user_a: Session) -> None:
    assert search(user_a, ids.A.collection) == (200, [ids.A.chunk])


def test_the_result_carries_what_the_api_needs(user_a: Session) -> None:
    result = user_a.rpc(
        "hybrid_search",
        {"query_text": "chunk", "query_embedding": QUERY, "collection": ids.A.collection},
    )
    (row,) = result.rows
    assert set(row) == {
        "chunk_id",
        "paper_id",
        "keyword_rank",
        "meaning_rank",
        "meaning_similarity",
        "rrf_score",
    }
    assert row["paper_id"] == ids.A.paper
    assert row["meaning_rank"] == 1 and row["keyword_rank"] == 1
    assert abs(row["meaning_similarity"] - 1.0) < 1e-6


def test_another_students_collection_returns_nothing(user_a: Session, user_b: Session) -> None:
    assert search(user_b, ids.A.collection) == (200, [])
    assert search(user_a, ids.B.collection) == (200, [])


def test_the_demo_is_searched_only_when_asked_for(user_a: Session) -> None:
    assert search(user_a, ids.A.collection)[1] == [ids.A.chunk]
    assert search(user_a, ids.DEMO.collection) == (200, [ids.DEMO.chunk])


def test_an_anonymous_session_searches_the_demo_and_nothing_else(anon: Session) -> None:
    assert search(anon, ids.DEMO.collection) == (200, [ids.DEMO.chunk])
    assert search(anon, ids.A.collection) == (200, [])


def test_the_bare_anon_key_may_not_call_it(nobody: Session) -> None:
    status, found = search(nobody, ids.DEMO.collection)
    assert status in (401, 403) and found == []

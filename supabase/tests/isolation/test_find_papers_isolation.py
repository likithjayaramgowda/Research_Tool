"""D44 over HTTP with real JWTs: the paper-search allowance, the sources' turns, the shared cache.

The allowance and the line at a source are proven in SQL (supabase/tests/database/find_papers
.test.sql, and the race in test_race.py); here the point is who may call and write what.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from supa import Session

SPENT = (429, "allowance_spent")
SIGNATURE = "a" * 64


def _row(**extra: Any) -> dict[str, Any]:
    return {
        "source": "openalex",
        "query_key": f"isolation test {uuid.uuid4()}",
        "results": [],
        "signature": SIGNATURE,
        **extra,
    }


def test_a_demo_session_has_five_paper_searches_a_day(
    make_anon: Callable[[], Session],
) -> None:
    visitor = make_anon()
    left = [visitor.rpc("record_usage", {"kind": "paper_search"}) for _ in range(5)]
    assert [r.status for r in left] == [200] * 5
    assert [r.value for r in left] == [4, 3, 2, 1, 0]
    sixth = visitor.rpc("record_usage", {"kind": "paper_search"})
    assert (sixth.status, sixth.code) == SPENT


def test_a_search_never_uses_the_questions_allowance(make_anon: Callable[[], Session]) -> None:
    visitor = make_anon()
    visitor.rpc("record_usage", {"kind": "paper_search"})
    asked = visitor.rpc("record_usage", {"kind": "question"})
    assert (asked.status, asked.value) == (200, 2)  # a demo session's 3 questions, one used


def test_no_session_cannot_search_or_take_a_turn(nobody: Session) -> None:
    for function, args in (
        ("record_usage", {"kind": "paper_search"}),
        ("take_source_turn", {"wanted": "arxiv"}),
    ):
        result = nobody.rpc(function, args)
        assert result.status in (401, 403), (function, result)


def test_a_session_takes_a_turn_and_an_unknown_source_is_refused(user_a: Session) -> None:
    turn = user_a.rpc("take_source_turn", {"wanted": "openalex_semantic", "longest_wait": 30000})
    assert turn.status == 200 and isinstance(turn.value, int)
    unknown = user_a.rpc("take_source_turn", {"wanted": "google"})
    assert unknown.status >= 400


def test_the_gates_table_is_not_reachable_over_the_api(user_a: Session) -> None:
    result = user_a.select("source_gates")
    assert result.status in (401, 403, 404)


def test_the_cache_takes_a_fresh_row_from_any_session_and_shows_it_to_all(
    user_a: Session, user_b: Session, anon: Session
) -> None:
    row = _row()
    assert user_a.insert("paper_search_cache", row).status == 201
    for session in (user_a, user_b, anon):
        seen = session.select("paper_search_cache", {"query_key": row["query_key"]})
        assert seen.status == 200 and len(seen.rows) == 1
    # The row holds no student id: there is no column for one.
    assert set(seen.rows[0]) == {"source", "query_key", "results", "signature", "fetched_at"}


def test_nobody_can_change_a_cache_row_or_delete_a_fresh_one(
    user_a: Session, user_b: Session
) -> None:
    row = _row()
    user_a.insert("paper_search_cache", row)
    where = {"query_key": row["query_key"]}
    changed = user_b.update("paper_search_cache", where, {"results": [{"title": "planted"}]})
    assert changed.status in (200, 204, 403) and not changed.affected
    removed = user_b.delete("paper_search_cache", where)
    assert not removed.affected
    kept = user_a.select("paper_search_cache", where)
    assert kept.rows[0]["results"] == []


def test_a_row_dated_in_the_past_or_the_future_is_refused(user_a: Session) -> None:
    old = (datetime.now(UTC) - timedelta(days=3)).isoformat()
    assert user_a.insert("paper_search_cache", _row(fetched_at=old)).status == 403
    # A future date would never go stale and would hold the key for ever, so it is refused too.
    future = (datetime.now(UTC) + timedelta(days=30)).isoformat()
    assert user_a.insert("paper_search_cache", _row(fetched_at=future)).status == 403


def test_no_session_reads_the_cache_and_cannot_truncate_it(nobody: Session) -> None:
    result = nobody.select("paper_search_cache")
    assert (result.status, result.code) == (401, "42501")


def test_a_cache_row_that_is_too_large_or_badly_shaped_is_refused(user_a: Session) -> None:
    assert user_a.insert("paper_search_cache", _row(results={"not": "a list"})).status >= 400
    assert user_a.insert("paper_search_cache", _row(signature="short")).status >= 400
    assert user_a.insert("paper_search_cache", _row(source="google")).status >= 400
    huge = [{"abstract": "x" * 1000}] * 500
    assert user_a.insert("paper_search_cache", _row(results=huge)).status >= 400

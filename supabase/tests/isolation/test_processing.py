"""The worker's database functions are closed to everyone who is not the worker."""

from __future__ import annotations

from typing import Any

import ids
import pytest
from supa import Session

CALLS: dict[str, dict[str, Any]] = {
    "parse_jobs_read": {"visibility_seconds": 600},
    "parse_jobs_done": {"job": 1},
    "parse_jobs_retry": {"job": 1, "delay_seconds": 600},
    "parse_jobs_waiting": {},
    "replace_chunks": {"paper": ids.A.paper, "new_chunks": []},
}


@pytest.mark.parametrize("function", CALLS)
@pytest.mark.parametrize("who", ["user_a", "user_b", "anon", "nobody"])
def test_no_one_but_the_worker_may_call_it(
    who: str, function: str, request: pytest.FixtureRequest, user_a: Session
) -> None:
    caller: Session = request.getfixturevalue(who)
    before = user_a.select("chunks", {"paper_id": ids.A.paper}).rows
    response = caller.raw_rpc(function, CALLS[function])
    assert response.status_code in (401, 403), response.text
    assert response.json()["code"] == "42501"
    # Not even the owner could empty their own paper's chunks this way.
    assert user_a.select("chunks", {"paper_id": ids.A.paper}).rows == before and before


@pytest.mark.parametrize("column", ["progress", "page_count", "error"])
def test_a_user_cannot_write_what_the_worker_reports(user_a: Session, column: str) -> None:
    result = user_a.update("papers", {"id": ids.A.paper}, {column: None})
    assert result.status in (401, 403) and result.code == "42501"

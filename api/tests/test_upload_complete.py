"""POST /api/v1/uploads/{paper_id}/complete."""

from typing import Any

import pytest
from fake_supabase import USER, FakeSupabase
from fastapi.testclient import TestClient

from app.main import app
from app.supabase import Reply

client = TestClient(app)
AUTH = {"Authorization": "Bearer a.b.c"}
PAPER = "33333333-3333-3333-3333-333333333333"
URL = f"/api/v1/uploads/{PAPER}/complete"
PATH = f"{USER}/{PAPER}.pdf"


def _paper(status: str = "uploading") -> dict[str, Any]:
    return {"id": PAPER, "storage_path": PATH, "status": status, "file_size_bytes": 10}


def _code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def test_a_stored_file_moves_the_paper_on(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, response.json()) == (
        200,
        {"paper_id": PAPER, "status": "uploaded", "worker_paused": False},
    )
    (read,) = supabase.made("GET", "/rest/v1/papers")
    assert read.query["collections.owner_id"] == f"eq.{USER}"
    (info,) = supabase.made("GET", "/storage/v1/object/info/")
    assert info.path.endswith(f"/papers/{PATH}")
    (patch,) = supabase.made("PATCH", "/rest/v1/papers")
    assert patch.body == {"status": "uploaded"}
    assert patch.query == {"id": f"eq.{PAPER}", "status": "eq.uploading"}


@pytest.mark.parametrize(
    "info", [Reply(400, {"statusCode": "404", "error": "not_found"}), Reply(404, {})]
)
def test_no_file_means_no_step(supabase: FakeSupabase, info: Reply) -> None:
    supabase.papers = [_paper()]
    supabase.info = info
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (409, "file_missing")
    assert supabase.made("PATCH", "/rest/v1/papers") == []


@pytest.mark.parametrize("info", [Reply(500, {}), Reply(400, {"statusCode": "400"})])
def test_a_storage_failure_is_not_mistaken_for_a_missing_file(
    supabase: FakeSupabase, info: Reply
) -> None:
    supabase.papers = [_paper()]
    supabase.info = info
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")


def test_a_paper_that_is_not_yours_is_not_found(supabase: FakeSupabase) -> None:
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (404, "paper_not_found")
    assert supabase.made("GET", "/storage/") == []


@pytest.mark.parametrize("status", ["uploaded", "reading", "ready", "failed"])
def test_completing_again_just_reports_the_status(supabase: FakeSupabase, status: str) -> None:
    supabase.papers = [_paper(status)]
    response = client.post(URL, headers=AUTH)
    assert response.json() == {"paper_id": PAPER, "status": status, "worker_paused": False}
    assert supabase.made("PATCH", "/rest/v1/papers") == []


@pytest.mark.parametrize(
    ("second_read", "status", "answer"),
    [([_paper("uploaded")], 200, "uploaded"), ([], 404, None)],
    ids=["completed-elsewhere", "deleted-meanwhile"],
)
def test_losing_a_race_reports_what_happened(
    supabase: FakeSupabase, second_read: list[dict[str, Any]], status: int, answer: str | None
) -> None:
    supabase.paper_reads = [[_paper()], second_read]
    supabase.patched = Reply(200, [])
    response = client.post(URL, headers=AUTH)
    assert response.status_code == status
    if answer:
        assert response.json()["status"] == answer


def test_a_refused_step_is_a_502(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.patched = Reply(403, {"code": "42501", "message": "status_change_refused"})
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")


def test_the_id_must_be_a_uuid(supabase: FakeSupabase) -> None:
    assert client.post("/api/v1/uploads/not-a-uuid/complete", headers=AUTH).status_code == 422


def test_anonymous_sessions_are_refused(supabase: FakeSupabase) -> None:
    supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (403, "anonymous_not_allowed")


@pytest.mark.parametrize(("stored", "accepted"), [(1, True), (10, True), (11, False)])
def test_the_stored_file_may_not_be_larger_than_declared(
    supabase: FakeSupabase, stored: int, accepted: bool
) -> None:
    supabase.papers = [_paper()]
    supabase.info = Reply(200, {"size": stored})
    response = client.post(URL, headers=AUTH)
    assert (response.status_code == 200) is accepted
    assert bool(supabase.made("PATCH", "/rest/v1/papers")) is accepted
    if accepted:
        assert supabase.made("DELETE", "/") == []
    else:
        assert (response.status_code, _code(response)) == (413, "file_larger_than_declared")
        changes = [(c.method, c.path) for c in supabase.calls if c.method == "DELETE"]
        assert changes == [("DELETE", "/rest/v1/papers"), ("DELETE", "/storage/v1/object/papers")]
        (removal,) = supabase.made("DELETE", "/storage/v1/object/papers")
        assert removal.body == {"prefixes": [PATH]}


@pytest.mark.parametrize("info", [Reply(200, {}), Reply(200, {"size": "10"})])
def test_a_file_of_unknown_size_is_not_accepted(supabase: FakeSupabase, info: Reply) -> None:
    supabase.papers = [_paper()]
    supabase.info = info
    response = client.post(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")
    assert supabase.made("PATCH", "/rest/v1/papers") == []

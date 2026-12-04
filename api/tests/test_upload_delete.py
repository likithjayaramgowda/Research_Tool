"""DELETE /api/v1/papers/{id} and the sweep of files with no paper."""

from typing import Any

import pytest
from fake_supabase import USER, FakeSupabase
from fastapi.testclient import TestClient

from app.main import app
from app.supabase import Reply

client = TestClient(app)
AUTH = {"Authorization": "Bearer a.b.c"}
PAPER = "33333333-3333-3333-3333-333333333333"
URL = f"/api/v1/papers/{PAPER}"
PATH = f"{USER}/{PAPER}.pdf"
CLEANUP = "/api/v1/uploads/cleanup"
INTENT = "/api/v1/uploads/intent"
FILE = {"file_name": "a.pdf", "size": 1, "content_type": "application/pdf"}


def _paper() -> dict[str, Any]:
    return {"id": PAPER, "storage_path": PATH, "status": "uploaded", "file_size_bytes": 1}


def _code(response: Any) -> str:
    return str(response.json()["detail"]["code"])


def _removed(fake: FakeSupabase) -> list[list[str]]:
    return [c.body["prefixes"] for c in fake.made("DELETE", "/storage/v1/object/papers")]


def test_the_row_goes_first_then_the_file(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    response = client.delete(URL, headers=AUTH)
    assert (response.status_code, response.json()) == (
        200,
        {"paper_id": PAPER, "file_removed": True},
    )
    changes = [(c.method, c.path) for c in supabase.calls if c.method == "DELETE"]
    assert changes == [("DELETE", "/rest/v1/papers"), ("DELETE", "/storage/v1/object/papers")]
    assert _removed(supabase) == [[PATH]]


def test_if_the_row_cannot_be_deleted_the_file_is_not_touched(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.deleted = Reply(500, {})
    response = client.delete(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")
    assert _removed(supabase) == []


@pytest.mark.parametrize("papers", [[], [_paper()]], ids=["not-yours", "gone-meanwhile"])
def test_a_paper_you_cannot_delete_is_not_found(
    supabase: FakeSupabase, papers: list[dict[str, Any]]
) -> None:
    supabase.papers = papers
    supabase.deleted = Reply(200, [])
    response = client.delete(URL, headers=AUTH)
    assert (response.status_code, _code(response)) == (404, "paper_not_found")
    assert _removed(supabase) == []


def test_a_file_that_will_not_go_is_reported_not_hidden(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.removal = Reply(500, {})
    response = client.delete(URL, headers=AUTH)
    assert response.json() == {"paper_id": PAPER, "file_removed": False}


def test_a_removal_that_silently_does_nothing_is_noticed(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.removal = Reply(200, [])  # nothing removed, and the file is still there
    assert client.delete(URL, headers=AUTH).json()["file_removed"] is False


def test_a_paper_whose_file_never_arrived_deletes_cleanly(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.removal = Reply(200, [])
    supabase.info = Reply(400, {"statusCode": "404"})
    assert client.delete(URL, headers=AUTH).json()["file_removed"] is True


def test_cleanup_removes_only_files_without_a_paper(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.files = [f"{PAPER}.pdf", "stray.pdf"]
    response = client.post(CLEANUP, headers=AUTH)
    assert response.json() == {"removed": 1}
    assert _removed(supabase) == [[f"{USER}/stray.pdf"]]
    (listing,) = supabase.made("POST", "/storage/v1/object/list/")
    assert listing.body["prefix"] == USER  # only ever the caller's own folder
    order = [c.path for c in supabase.calls]
    assert order.index("/storage/v1/object/list/papers") < order.index("/rest/v1/papers")


@pytest.mark.parametrize("files", [[], [f"{PAPER}.pdf"]], ids=["empty", "all-wanted"])
def test_cleanup_with_nothing_stray_removes_nothing(
    supabase: FakeSupabase, files: list[str]
) -> None:
    supabase.papers = [_paper()]
    supabase.files = files
    assert client.post(CLEANUP, headers=AUTH).json() == {"removed": 0}
    assert _removed(supabase) == []


def test_if_the_papers_cannot_be_read_nothing_is_removed(supabase: FakeSupabase) -> None:
    """Removing files without knowing which are wanted would destroy a library."""
    supabase.files = ["a.pdf"]
    supabase.unreachable = {"/rest/v1/papers"}
    response = client.post(CLEANUP, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")
    assert _removed(supabase) == []


def test_an_upload_sweeps_on_the_way_and_survives_a_failed_sweep(supabase: FakeSupabase) -> None:
    supabase.files = ["stray.pdf"]
    assert client.post(INTENT, json=FILE, headers=AUTH).status_code == 201
    assert _removed(supabase) == [[f"{USER}/stray.pdf"]]
    supabase.unreachable = {"/storage/v1/object/list/papers"}
    assert client.post(INTENT, json=FILE, headers=AUTH).status_code == 201


@pytest.mark.parametrize(("method", "url"), [("DELETE", URL), ("POST", CLEANUP)])
def test_anonymous_sessions_are_refused(supabase: FakeSupabase, method: str, url: str) -> None:
    supabase.user = Reply(200, {"id": USER, "is_anonymous": True})
    response = client.request(method, url, headers=AUTH)
    assert (response.status_code, _code(response)) == (403, "anonymous_not_allowed")
    assert len(supabase.calls) == 1


def test_a_delete_also_sweeps_older_strays(supabase: FakeSupabase) -> None:
    supabase.papers = [_paper()]
    supabase.files = ["stray.pdf"]
    assert client.delete(URL, headers=AUTH).status_code == 200
    assert _removed(supabase) == [[PATH], [f"{USER}/stray.pdf"]]

"""DELETE /api/v1/papers/{id} and the sweep of files with no paper."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fake_supabase import USER, FakeSupabase
from fastapi.testclient import TestClient

from app.main import app
from app.supabase import Reply
from app.uploads import UNFINISHED_AFTER, unfinished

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
    assert response.json() == {"removed": 1, "expired": 0}
    assert _removed(supabase) == [[f"{USER}/stray.pdf"]]
    (listing,) = supabase.made("POST", "/storage/v1/object/list/")
    assert listing.body["prefix"] == USER  # only ever the caller's own folder
    order = [c.path for c in supabase.calls]
    # The rows that decide what is wanted are read after the files were listed.
    last_read = max(i for i, path in enumerate(order) if path == "/rest/v1/papers")
    assert order.index("/storage/v1/object/list/papers") < last_read


@pytest.mark.parametrize("files", [[], [f"{PAPER}.pdf"]], ids=["empty", "all-wanted"])
def test_cleanup_with_nothing_stray_removes_nothing(
    supabase: FakeSupabase, files: list[str]
) -> None:
    supabase.papers = [_paper()]
    supabase.files = files
    assert client.post(CLEANUP, headers=AUTH).json() == {"removed": 0, "expired": 0}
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


def _waiting(paper_id: str, age: timedelta, status: str = "uploading") -> dict[str, Any]:
    return {
        "id": paper_id,
        "storage_path": f"{USER}/{paper_id}.pdf",
        "status": status,
        "file_size_bytes": 1,
        "created_at": (datetime.now(UTC) - age).isoformat(),
    }


def test_only_old_uploads_still_waiting_count_as_unfinished() -> None:
    now = datetime(2026, 12, 4, 12, tzinfo=UTC)

    def row(paper_id: str, age: timedelta, status: str = "uploading") -> dict[str, Any]:
        return {"id": paper_id, "status": status, "created_at": (now - age).isoformat()}

    second = timedelta(seconds=1)
    papers = [
        row("just-inside", UNFINISHED_AFTER),
        row("just-past", UNFINISHED_AFTER + second),
        row("new", timedelta(0)),
        row("old-but-uploaded", timedelta(days=3), "uploaded"),
        row("old-but-ready", timedelta(days=3), "ready"),
    ]
    assert unfinished(papers, now) == ["just-past"]
    assert timedelta(hours=2) < UNFINISHED_AFTER < timedelta(hours=3)


def test_cleanup_drops_unfinished_uploads_and_then_their_files(supabase: FakeSupabase) -> None:
    old = _waiting("old", timedelta(hours=3))
    new = _waiting("new", timedelta(minutes=5))
    supabase.paper_reads = [[old, new], [new]]
    supabase.files = ["old.pdf", "new.pdf"]
    supabase.deleted = Reply(200, [{"id": "old"}])
    assert client.post(CLEANUP, headers=AUTH).json() == {"removed": 1, "expired": 1}
    (delete,) = supabase.made("DELETE", "/rest/v1/papers")
    # Still waiting is part of the delete itself, so a paper completed meanwhile survives.
    assert delete.query == {"id": "in.(old)", "status": "eq.uploading"}
    assert _removed(supabase) == [[f"{USER}/old.pdf"]]


def test_an_unfinished_upload_with_no_file_is_still_dropped(supabase: FakeSupabase) -> None:
    supabase.paper_reads = [[_waiting("old", timedelta(hours=3))]]
    assert client.post(CLEANUP, headers=AUTH).json() == {"removed": 0, "expired": 1}

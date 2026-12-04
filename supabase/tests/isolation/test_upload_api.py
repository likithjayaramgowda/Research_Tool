"""The upload endpoints against a real local Supabase, with real sessions.

api/tests covers every branch with a pretend Supabase. These prove the parts only the real one
can: that the user's token is enough to sign an upload (no service-role key), that the limits
hold when intents race, and that the file really arrives and really goes.
"""

from __future__ import annotations

import subprocess
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import ids
import pytest
from fastapi.testclient import TestClient
from supa import Session, Settings, local_db_container

from app.main import app
from litlens_core.limits import MAX_FILE_BYTES, MAX_PAPERS

SUPABASE_DIR = Path(__file__).resolve().parents[2]
BUCKET = "papers"
PDF = b"%PDF-1.4 a small test paper"


@pytest.fixture
def api(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", settings.url)
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", settings.anon_key)
    return TestClient(app)


def auth(session: Session) -> dict[str, str]:
    return {"Authorization": f"Bearer {session.access_token}"}


def file_body(size: int = len(PDF), name: str = "paper.pdf") -> dict[str, Any]:
    return {"file_name": name, "size": size, "content_type": "application/pdf"}


def intent(api: TestClient, session: Session, **kwargs: Any) -> tuple[int, dict[str, Any]]:
    response = api.post("/api/v1/uploads/intent", json=file_body(**kwargs), headers=auth(session))
    return response.status_code, response.json()


def own_papers(session: Session) -> list[dict[str, Any]]:
    return [r for r in session.select("papers").rows if r["collection_id"] != ids.DEMO_COLLECTION]


@pytest.fixture(scope="module")
def student(make_user: Callable[[], Session]) -> Session:
    """A brand-new user: no library yet, empty limits."""
    return make_user()


def test_a_new_users_intent_creates_library_and_row_and_the_url_takes_the_file(
    api: TestClient, student: Session
) -> None:
    status, body = intent(api, student, name="First.pdf")
    assert status == 201, body
    (row,) = student.select("papers", {"id": body["paper_id"]}).rows
    assert (row["status"], row["file_size_bytes"], row["original_filename"]) == (
        "uploading",
        len(PDF),
        "First.pdf",
    )
    assert row["storage_path"] == f"{student.user_id}/{body['paper_id']}.pdf"
    (collection,) = [
        r for r in student.select("collections").rows if r["owner_id"] == student.user_id
    ]
    assert row["collection_id"] == collection["id"]

    assert student.put_signed(body["upload_url"], PDF) == 200
    assert student.download(BUCKET, row["storage_path"]) == (200, PDF)

    # A second upload goes into the same library.
    second = intent(api, student, name="Second.pdf")[1]["paper_id"]
    (other,) = student.select("papers", {"id": second}).rows
    assert other["collection_id"] == collection["id"]


def test_an_anonymous_session_is_refused_and_writes_nothing(api: TestClient, anon: Session) -> None:
    status, body = intent(api, anon)
    assert (status, body["detail"]["code"]) == (403, "anonymous_not_allowed")
    assert {r["collection_id"] for r in anon.select("papers").rows} == {ids.DEMO_COLLECTION}


def test_a_forged_token_is_refused(api: TestClient) -> None:
    response = api.post(
        "/api/v1/uploads/intent", json=file_body(), headers={"Authorization": "Bearer a.b.c"}
    )
    assert (response.status_code, response.json()["detail"]["code"]) == (401, "not_signed_in")


def test_an_oversized_file_is_refused(api: TestClient, student: Session) -> None:
    status, body = intent(api, student, size=MAX_FILE_BYTES + 1)
    assert (status, body["detail"]["code"]) == (413, "file_too_large")


def test_the_total_size_limit_across_uploads(
    api: TestClient, make_user: Callable[[], Session]
) -> None:
    user = make_user()
    for _ in range(2):
        assert intent(api, user, size=MAX_FILE_BYTES)[0] == 201
    status, body = intent(api, user, size=MAX_FILE_BYTES)  # 60 MiB would be too much
    assert (status, body["detail"]["code"]) == (409, "storage_limit_reached")
    assert intent(api, user, size=10 * 1024 * 1024)[0] == 201  # exactly 50 MiB is allowed
    assert len(own_papers(user)) == 3


def test_a_direct_insert_cannot_skip_the_limits(
    make_user: Callable[[], Session],
) -> None:
    """Without the API at all: the database refuses the same way."""
    user = make_user()
    collection = str(uuid.uuid4())
    assert (
        user.insert(
            "collections", {"id": collection, "owner_id": user.user_id, "name": "one"}
        ).status
        == 201
    )
    second = str(uuid.uuid4())
    assert (
        user.insert("collections", {"id": second, "owner_id": user.user_id, "name": "two"}).status
        == 201
    )

    def add(into: str) -> tuple[int, str | None]:
        paper = str(uuid.uuid4())
        result = user.insert(
            "papers",
            {
                "id": paper,
                "collection_id": into,
                "storage_path": f"{user.user_id}/{paper}.pdf",
                "original_filename": "x.pdf",
                "file_size_bytes": 20 * 1024 * 1024,
            },
        )
        return result.status, result.code

    assert add(collection)[0] == 201
    assert add(second)[0] == 201
    # A second collection does not give a second allowance: the limit is per student.
    assert add(second) == (409, "PT409")


def test_intents_racing_for_the_last_two_places(
    api: TestClient, make_user: Callable[[], Session]
) -> None:
    user = make_user()
    first = intent(api, user)[1]
    assert "paper_id" in first
    (row,) = user.select("papers", {"id": first["paper_id"]}).rows
    for _ in range(MAX_PAPERS - 3):
        paper = str(uuid.uuid4())
        assert (
            user.insert(
                "papers",
                {
                    "id": paper,
                    "collection_id": row["collection_id"],
                    "storage_path": f"{user.user_id}/{paper}.pdf",
                    "original_filename": "x.pdf",
                    "file_size_bytes": 1,
                },
            ).status
            == 201
        )
    assert len(own_papers(user)) == MAX_PAPERS - 2

    def attempt(_: int) -> tuple[int, dict[str, Any]]:
        return intent(api, user)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, range(8)))
    assert sorted(status for status, _ in results) == [201, 201] + [409] * 6, results
    assert {b["detail"]["code"] for s, b in results if s == 409} == {"paper_limit_reached"}
    assert len(own_papers(user)) == MAX_PAPERS


# ── completing ──────────────────────────────────────────────────────────────────────────────
def queued_jobs(paper: str) -> int:
    """How many parse jobs name this paper. Read inside the local database container: no API
    role may read the queue, which is the point."""
    wanted = uuid.UUID(paper)  # a real id, so it is safe inside the query text
    query = f"select count(*) from pgmq.q_parse_jobs where message ->> 'paper_id' = '{wanted}'"
    container = local_db_container(SUPABASE_DIR / "config.toml")
    run = subprocess.run(
        ["docker", "exec", container, "psql", "-U", "postgres", "-X", "-At", "-c", query],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(run.stdout.strip())


def finish(api: TestClient, session: Session, paper: str) -> tuple[int, dict[str, Any]]:
    response = api.post(f"/api/v1/uploads/{paper}/complete", headers=auth(session))
    return response.status_code, response.json()


def test_complete_only_after_the_file_arrives_and_queues_one_job(
    api: TestClient, make_user: Callable[[], Session], user_b: Session
) -> None:
    user = make_user()
    body = intent(api, user)[1]
    paper = body["paper_id"]

    status, answer = finish(api, user, paper)
    assert (status, answer["detail"]["code"]) == (409, "file_missing")
    assert queued_jobs(paper) == 0

    assert user.put_signed(body["upload_url"], PDF) == 200
    assert finish(api, user_b, paper)[0] == 404  # not B's to complete
    assert finish(api, user, paper) == (200, {"paper_id": paper, "status": "uploaded"})
    assert user.select("papers", {"id": paper}).rows[0]["status"] == "uploaded"
    assert queued_jobs(paper) == 1

    assert finish(api, user, paper) == (200, {"paper_id": paper, "status": "uploaded"})
    assert queued_jobs(paper) == 1
    # Once uploaded, the stored file can no longer be swapped.
    assert user.upload(BUCKET, f"{user.user_id}/{paper}.pdf", PDF, upsert=True) != 200


def test_nobody_completes_a_demo_paper(api: TestClient, user_a: Session) -> None:
    assert finish(api, user_a, ids.DEMO.paper)[0] == 404


# ── deleting ────────────────────────────────────────────────────────────────────────────────
def uploaded(api: TestClient, session: Session) -> tuple[str, str]:
    """A finished upload; returns the paper id and its storage path."""
    body = intent(api, session)[1]
    assert session.put_signed(body["upload_url"], PDF) == 200
    assert finish(api, session, body["paper_id"])[0] == 200
    return body["paper_id"], f"{session.user_id}/{body['paper_id']}.pdf"


def test_delete_removes_the_row_and_the_file(
    api: TestClient, make_user: Callable[[], Session], user_b: Session
) -> None:
    user = make_user()
    paper, path = uploaded(api, user)
    assert api.delete(f"/api/v1/papers/{paper}", headers=auth(user_b)).status_code == 404
    assert user.download(BUCKET, path) == (200, PDF)

    response = api.delete(f"/api/v1/papers/{paper}", headers=auth(user))
    assert response.json() == {"paper_id": paper, "file_removed": True}
    assert user.select("papers", {"id": paper}).rows == []
    assert user.download(BUCKET, path)[0] != 200
    assert user.list_folder(BUCKET, user.user_id) == (200, [])
    assert api.delete(f"/api/v1/papers/{paper}", headers=auth(user)).status_code == 404


def test_cleanup_finds_a_file_left_without_a_paper(
    api: TestClient, make_user: Callable[[], Session]
) -> None:
    """As after an interrupted delete: the row is gone, the file is not."""
    user = make_user()
    keep, keep_path = uploaded(api, user)
    gone, gone_path = uploaded(api, user)
    assert user.delete("papers", {"id": gone}).affected == 1
    assert user.download(BUCKET, gone_path)[0] == 200

    response = api.post("/api/v1/uploads/cleanup", headers=auth(user))
    assert response.json() == {"removed": 1}
    assert user.download(BUCKET, gone_path)[0] != 200
    assert user.download(BUCKET, keep_path)[0] == 200
    assert len(user.select("papers", {"id": keep}).rows) == 1


def test_nobody_deletes_a_demo_paper_through_the_api(api: TestClient, user_a: Session) -> None:
    response = api.delete(f"/api/v1/papers/{ids.DEMO.paper}", headers=auth(user_a))
    assert response.status_code == 404
    assert len(user_a.select("papers", {"id": ids.DEMO.paper}).rows) == 1

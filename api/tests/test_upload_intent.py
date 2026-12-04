"""POST /api/v1/uploads/intent: who may call it, every refusal, and what success does."""

import uuid

import pytest
from fake_supabase import ANON_KEY, COLLECTION, URL, USER, FakeSupabase
from fastapi.testclient import TestClient

from app.errors import ERRORS, all_codes
from app.main import app
from app.session import bearer_token
from app.supabase import Reply
from litlens_core.limits import MAX_FILE_BYTES, MAX_PAPERS, MAX_STUDENT_BYTES

client = TestClient(app)
INTENT = "/api/v1/uploads/intent"
TOKEN = "header.payload.signature"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
FILE = {"file_name": "A study.pdf", "size": 1234, "content_type": "application/pdf"}


def _code(response: object) -> str:
    return str(response.json()["detail"]["code"])  # type: ignore[attr-defined]


def _held(count: int, size: int = 1) -> list[dict[str, object]]:
    return [
        {
            "id": str(i),
            "file_size_bytes": size,
            "storage_path": f"{USER}/{i}.pdf",
            "status": "uploaded",
        }
        for i in range(count)
    ]


def test_success_creates_a_waiting_paper_and_returns_a_signed_url(supabase: FakeSupabase) -> None:
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert response.status_code == 201, response.text
    body = response.json()
    (insert,) = supabase.made("POST", "/rest/v1/papers")
    paper = body["paper_id"]
    assert str(uuid.UUID(paper)) == paper
    assert insert.body == {
        "id": paper,
        "collection_id": COLLECTION,
        "storage_path": f"{USER}/{paper}.pdf",
        "original_filename": "A study.pdf",
        "file_size_bytes": 1234,  # the declared size is stored (open item 13)
        "status": "uploading",
    }
    (sign,) = supabase.made("POST", "/storage/v1/object/upload/sign/")
    assert sign.path.endswith(f"/papers/{USER}/{paper}.pdf")
    assert body["upload_url"] == f"{URL}/storage/v1/object/upload/sign/papers/x?token=t"
    assert supabase.closed == 1


def test_every_call_carries_the_users_token_and_only_the_public_key(supabase: FakeSupabase) -> None:
    client.post(INTENT, json=FILE, headers=AUTH)
    assert supabase.calls
    for call in supabase.calls:
        assert call.headers["Authorization"] == f"Bearer {TOKEN}"
        assert call.headers["apikey"] == ANON_KEY


def test_only_the_users_own_collection_and_papers_are_asked_for(supabase: FakeSupabase) -> None:
    client.post(INTENT, json=FILE, headers=AUTH)
    (collections,) = supabase.made("GET", "/rest/v1/collections")
    assert collections.query["owner_id"] == f"eq.{USER}"  # never the ownerless demo
    reads = supabase.made("GET", "/rest/v1/papers")
    assert reads and all(r.query["collections.owner_id"] == f"eq.{USER}" for r in reads)


def test_a_first_upload_creates_the_library(supabase: FakeSupabase) -> None:
    supabase.collections = []
    assert client.post(INTENT, json=FILE, headers=AUTH).status_code == 201
    (created,) = supabase.made("POST", "/rest/v1/collections")
    assert created.body == {"owner_id": USER, "name": "My library"}


@pytest.mark.parametrize(
    "header", [None, "", "token", "Basic abc", "Bearer ", "Bearer a b", "Bearer a.b!c"]
)
def test_without_a_bearer_token_nothing_is_called(
    supabase: FakeSupabase, header: str | None
) -> None:
    headers = {} if header is None else {"Authorization": header}
    response = client.post(INTENT, json=FILE, headers=headers)
    assert (response.status_code, _code(response)) == (401, "not_signed_in")
    assert supabase.calls == []


def test_bearer_token() -> None:
    assert bearer_token(f"Bearer {TOKEN}") == TOKEN
    assert bearer_token("Bearer a\nX-Evil: 1") is None
    assert bearer_token(None) is None


@pytest.mark.parametrize("status", [401, 403])
def test_a_token_supabase_rejects_is_refused(supabase: FakeSupabase, status: int) -> None:
    supabase.user = Reply(status, {"msg": "bad token"})
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (401, "not_signed_in")
    assert len(supabase.calls) == 1


@pytest.mark.parametrize("claim", [True, None, "false"])
def test_anonymous_sessions_are_refused(supabase: FakeSupabase, claim: object) -> None:
    """Only an explicit is_anonymous=false counts as a Google user (D8)."""
    supabase.user = Reply(200, {"id": USER, "is_anonymous": claim})
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (403, "anonymous_not_allowed")
    assert len(supabase.calls) == 1  # nothing read, nothing written


@pytest.mark.parametrize(
    ("change", "status", "code"),
    [
        ({"file_name": " "}, 422, "invalid_file_name"),
        ({"content_type": "text/plain"}, 415, "not_a_pdf"),
        ({"file_name": "a.docx"}, 415, "not_a_pdf"),
        ({"size": 0}, 422, "file_empty"),
        ({"size": MAX_FILE_BYTES + 1}, 413, "file_too_large"),
    ],
)
def test_a_bad_file_is_refused_before_anything_is_written(
    supabase: FakeSupabase, change: dict[str, object], status: int, code: str
) -> None:
    response = client.post(INTENT, json={**FILE, **change}, headers=AUTH)
    assert (response.status_code, _code(response)) == (status, code)
    assert [c.path for c in supabase.calls] == ["/auth/v1/user"]


@pytest.mark.parametrize(
    ("papers", "size", "code"),
    [
        (_held(MAX_PAPERS), 1, "paper_limit_reached"),
        (_held(1, MAX_STUDENT_BYTES - 100), 101, "storage_limit_reached"),
    ],
)
def test_a_full_library_is_refused(
    supabase: FakeSupabase, papers: list[dict[str, object]], size: int, code: str
) -> None:
    supabase.papers = papers
    response = client.post(INTENT, json={**FILE, "size": size}, headers=AUTH)
    assert (response.status_code, _code(response)) == (409, code)
    assert supabase.made("POST", "/rest/v1/papers") == []


@pytest.mark.parametrize("code", ["paper_limit_reached", "storage_limit_reached"])
def test_the_databases_refusal_is_passed_on(supabase: FakeSupabase, code: str) -> None:
    """The race the API's own check cannot win: the trigger refuses, same code."""
    supabase.insert = Reply(409, {"code": "PT409", "message": code})
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (409, code)
    assert supabase.made("POST", "/storage/v1/object/upload/sign/") == []


@pytest.mark.parametrize(
    "reply", [Reply(409, {"message": "duplicate key"}), Reply(403, {}), Reply(500)]
)
def test_any_other_failed_insert_is_a_502(supabase: FakeSupabase, reply: Reply) -> None:
    supabase.insert = reply
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")


def test_if_no_url_can_be_signed_the_row_is_removed(supabase: FakeSupabase) -> None:
    supabase.sign = Reply(500, {})
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")
    (insert,) = supabase.made("POST", "/rest/v1/papers")
    (delete,) = supabase.made("DELETE", "/rest/v1/papers")
    assert delete.query == {"id": f"eq.{insert.body['id']}"}


@pytest.mark.parametrize("path", ["/auth/v1/user", "/rest/v1/collections", "/rest/v1/papers"])
def test_supabase_being_unreachable_is_a_502(supabase: FakeSupabase, path: str) -> None:
    supabase.unreachable = {path}
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (502, "supabase_unavailable")
    assert supabase.closed == 1


def test_missing_settings_are_a_503(
    supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("NEXT_PUBLIC_SUPABASE_URL")
    response = client.post(INTENT, json=FILE, headers=AUTH)
    assert (response.status_code, _code(response)) == (503, "not_configured")


def test_a_malformed_body_is_refused(supabase: FakeSupabase) -> None:
    assert client.post(INTENT, json={"file_name": "a.pdf"}, headers=AUTH).status_code == 422


def test_every_error_code_has_a_status_and_a_message() -> None:
    assert set(ERRORS) == all_codes()

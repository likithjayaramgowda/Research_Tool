"""The private `papers` bucket: per-user folders, plus a demo folder every session can read."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import ids
import pytest
from supa import Session
from test_papers import paper_row

from litlens_core.limits import MAX_FILE_BYTES

BUCKET = "papers"


COLLECTIONS = {ids.A_USER: ids.A.collection, ids.B_USER: ids.B.collection}


@dataclass(frozen=True)
class Upload:
    path: str
    data: bytes
    paper: str


def _waiting(session: Session) -> Upload:
    """A paper row waiting for its file, as the upload intent creates it. Nothing uploaded yet."""
    row = paper_row(session, COLLECTIONS[session.user_id])
    assert session.insert("papers", row).status == 201
    data = f"%PDF-1.4 test file {uuid.uuid4()}".encode()
    return Upload(path=row["storage_path"], data=data, paper=row["id"])


def _upload(session: Session) -> Upload:
    upload = _waiting(session)
    assert session.upload(BUCKET, upload.path, upload.data) == 200
    return upload


def _discard(session: Session, upload: Upload) -> None:
    session.remove(BUCKET, [upload.path])
    session.delete("papers", {"id": upload.paper})


@pytest.fixture(scope="module")
def file_a(user_a: Session) -> Iterator[Upload]:
    """A uploads into their own folder (this exercises the upload policy as well)."""
    upload = _upload(user_a)
    yield upload
    _discard(user_a, upload)


@pytest.fixture(scope="module")
def file_b(user_b: Session) -> Iterator[Upload]:
    upload = _upload(user_b)
    yield upload
    _discard(user_b, upload)


def _folder(upload: Upload) -> str:
    return upload.path.split("/", 1)[0]


def _name(upload: Upload) -> str:
    return upload.path.split("/", 1)[1]


# ── own folder ─────────────────────────────────────────────────────────────────────────────
def test_owner_reads_and_lists_own_file(user_a: Session, file_a: Upload) -> None:
    assert user_a.download(BUCKET, file_a.path) == (200, file_a.data)
    assert _name(file_a) in user_a.list_folder(BUCKET, _folder(file_a))[1]


def test_owner_deletes_own_file(user_a: Session) -> None:
    upload = _upload(user_a)
    assert user_a.remove(BUCKET, [upload.path]) == [upload.path]
    assert user_a.download(BUCKET, upload.path)[0] != 200
    _discard(user_a, upload)


def test_bucket_accepts_only_pdfs(user_a: Session) -> None:
    waiting = _waiting(user_a)
    assert user_a.upload(BUCKET, waiting.path, b"hello", content_type="text/plain") != 200
    _discard(user_a, waiting)


# ── only for a waiting paper ───────────────────────────────────────────────────────────────
def test_a_file_without_a_paper_is_refused(user_a: Session) -> None:
    """Otherwise the 50 MB limit would mean nothing: files could be added with no row."""
    path = f"{user_a.user_id}/{uuid.uuid4()}.pdf"
    assert user_a.upload(BUCKET, path, b"%PDF-1.4 x") != 200
    assert user_a.sign_upload(BUCKET, path)[0] != 200


def test_a_paper_past_waiting_accepts_no_file(user_a: Session) -> None:
    """Seed paper A is 'ready' and has no stored object, so only its status can refuse."""
    path = f"{ids.A_USER}/a.pdf"
    assert user_a.upload(BUCKET, path, b"%PDF-1.4 x") != 200
    assert user_a.sign_upload(BUCKET, path)[0] != 200


def test_a_stored_file_cannot_be_overwritten(user_a: Session, file_a: Upload) -> None:
    assert user_a.upload(BUCKET, file_a.path, b"%PDF-1.4 swapped", upsert=True) != 200
    assert user_a.upload(BUCKET, file_a.path, b"%PDF-1.4 swapped") != 200
    assert user_a.download(BUCKET, file_a.path) == (200, file_a.data)


def test_a_signed_url_takes_the_waiting_papers_file_once(user_a: Session) -> None:
    waiting = _waiting(user_a)
    status, url = user_a.sign_upload(BUCKET, waiting.path)
    assert status == 200
    assert user_a.put_signed(url, waiting.data) == 200
    assert user_a.put_signed(url, b"%PDF-1.4 again") != 200
    assert user_a.download(BUCKET, waiting.path) == (200, waiting.data)
    _discard(user_a, waiting)


def test_nobody_else_can_get_a_url_for_a_users_waiting_paper(
    user_a: Session, user_b: Session, anon: Session
) -> None:
    waiting = _waiting(user_a)
    assert user_b.sign_upload(BUCKET, waiting.path)[0] != 200
    assert anon.sign_upload(BUCKET, waiting.path)[0] != 200
    _discard(user_a, waiting)


def test_bucket_is_private(nobody: Session, file_a: Upload) -> None:
    assert nobody.download_public(BUCKET, file_a.path) != 200


# ── another user's folder ──────────────────────────────────────────────────────────────────
def test_cannot_read_another_users_file(user_a: Session, file_b: Upload) -> None:
    status, body = user_a.download(BUCKET, file_b.path)
    assert status != 200
    assert file_b.data not in body


def test_cannot_list_another_users_folder(user_a: Session, file_b: Upload) -> None:
    assert user_a.list_folder(BUCKET, _folder(file_b))[1] == []


def test_cannot_upload_into_another_users_folder(
    user_a: Session, user_b: Session, file_b: Upload
) -> None:
    waiting = _waiting(user_b)  # even B's own waiting paper does not let A put the file there
    assert user_a.upload(BUCKET, waiting.path, b"%PDF-1.4 planted") != 200
    assert waiting.path.split("/", 1)[1] not in user_b.list_folder(BUCKET, _folder(file_b))[1]
    _discard(user_b, waiting)


def test_cannot_overwrite_another_users_file(
    user_a: Session, user_b: Session, file_b: Upload
) -> None:
    assert user_a.upload(BUCKET, file_b.path, b"%PDF-1.4 overwritten", upsert=True) != 200
    assert user_b.download(BUCKET, file_b.path) == (200, file_b.data)


def test_cannot_delete_another_users_file(user_a: Session, user_b: Session, file_b: Upload) -> None:
    assert user_a.remove(BUCKET, [file_b.path]) == []
    assert user_b.download(BUCKET, file_b.path) == (200, file_b.data)


# ── the demo folder ────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("who", ["anon", "user_a"])
def test_every_session_lists_the_demo_folder(who: str, request: pytest.FixtureRequest) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.list_folder(BUCKET, "demo") == (200, ["demo.pdf"])


def test_no_session_cannot_list_the_demo_folder(nobody: Session) -> None:
    assert nobody.list_folder(BUCKET, "demo")[1] == []


@pytest.mark.parametrize("who", ["anon", "user_a"])
def test_nobody_but_the_service_role_writes_the_demo_folder(
    who: str, request: pytest.FixtureRequest
) -> None:
    session: Session = request.getfixturevalue(who)
    assert session.upload(BUCKET, f"demo/{uuid.uuid4()}.pdf", b"%PDF-1.4 planted") != 200
    assert session.remove(BUCKET, ["demo/demo.pdf"]) == []


# ── anonymous sessions ─────────────────────────────────────────────────────────────────────
def test_anonymous_cannot_read_users_files(anon: Session, file_a: Upload) -> None:
    assert anon.download(BUCKET, file_a.path)[0] != 200
    assert anon.list_folder(BUCKET, _folder(file_a))[1] == []


def test_anonymous_cannot_upload_even_to_its_own_folder(anon: Session) -> None:
    assert anon.upload(BUCKET, f"{anon.user_id}/{uuid.uuid4()}.pdf", b"%PDF-1.4 x") != 200


# ── signed download URLs: how the PDF viewer reads a file (slice 2.4) ────────────────────────
# The seeded demo file is only a row (no service key here, so no bytes can be put there): these
# check who may sign. The browser test in viewer.spec.ts downloads a real demo file.
@pytest.mark.parametrize("who", ["user_a", "anon"])
def test_every_session_may_sign_the_demo_file(who: str, request: pytest.FixtureRequest) -> None:
    session: Session = request.getfixturevalue(who)
    status, url = session.sign_download(BUCKET, "demo/demo.pdf")
    assert status == 200
    assert "token=" in url


def test_the_owner_gets_a_signed_url_for_their_own_file(user_a: Session, file_a: Upload) -> None:
    status, url = user_a.sign_download(BUCKET, file_a.path)
    assert status == 200
    assert user_a.get_signed(url) == (200, file_a.data)


@pytest.mark.parametrize("who", ["user_b", "anon", "nobody"])
def test_nobody_else_gets_a_signed_url_for_a_users_file(
    who: str, request: pytest.FixtureRequest, file_a: Upload
) -> None:
    session: Session = request.getfixturevalue(who)
    status, url = session.sign_download(BUCKET, file_a.path)
    assert status != 200
    assert url == ""


def test_no_session_gets_no_signed_url_for_the_demo(nobody: Session) -> None:
    assert nobody.sign_download(BUCKET, "demo/demo.pdf")[0] != 200


def test_a_signed_url_opens_only_the_file_it_was_signed_for(
    user_a: Session, file_a: Upload, file_b: Upload
) -> None:
    status, url = user_a.sign_download(BUCKET, file_a.path)
    assert status == 200
    swapped = url.replace(file_a.path, file_b.path)
    assert swapped != url
    code, body = user_a.get_signed(swapped)
    assert code != 200
    assert file_b.data not in body


def test_a_signed_url_without_its_token_opens_nothing(user_a: Session, file_a: Upload) -> None:
    url = user_a.sign_download(BUCKET, file_a.path)[1]
    assert user_a.get_signed(url.split("?", 1)[0])[0] != 200


# ── the per-file backstop (R4: 20 MB a file) ─────────────────────────────────────────────────
MAX_FILE = MAX_FILE_BYTES  # the same constant the API will use (R4, D30)


def test_a_file_at_the_limit_is_accepted(user_a: Session) -> None:
    waiting = _waiting(user_a)
    assert user_a.upload(BUCKET, waiting.path, b"%PDF-1.4 " + b"0" * (MAX_FILE - 9)) == 200
    _discard(user_a, waiting)


def test_a_file_over_the_limit_is_refused(user_a: Session) -> None:
    waiting = _waiting(user_a)
    status = user_a.upload(BUCKET, waiting.path, b"%PDF-1.4 " + b"0" * (MAX_FILE - 8))
    assert status in (400, 413), status
    assert waiting.path.split("/", 1)[1] not in user_a.list_folder(BUCKET, user_a.user_id)[1]
    _discard(user_a, waiting)

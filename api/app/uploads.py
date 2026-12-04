"""The upload flow (ADR 0014): intent -> the browser uploads straight to Storage -> complete.

The file never passes through this API (Vercel caps request bodies at about 4.5 MB). The API
checks the limits, creates the paper's row with the user's own token, and hands back a signed
URL for that one file.

Deleting goes row first, then file. A paper the user can see therefore never points at a file
that is gone. If the second step fails, a file is left with no row; such a file is always
rubbish (Storage accepts one only for an existing paper), so `sweep` removes it the next time
this user loads their library, uploads or deletes.
"""

from __future__ import annotations

import contextlib
import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.errors import api_error
from app.session import CurrentUser, SignedIn
from app.supabase import SupabaseError, error_message
from litlens_core.uploads import LibraryProblem, check_file, check_library

router = APIRouter()


class IntentRequest(BaseModel):
    file_name: str
    #: In bytes, as the browser reports it. The client's word: see open item 13.
    size: int
    content_type: str


class IntentResponse(BaseModel):
    paper_id: str
    #: PUT the file's bytes here, with Content-Type application/pdf. Valid for two hours.
    upload_url: str


_DATABASE_REFUSALS: dict[str, LibraryProblem] = {
    "paper_limit_reached": "paper_limit_reached",
    "storage_limit_reached": "storage_limit_reached",
}


def sweep(caller: SignedIn) -> int:
    """Remove the caller's files that no paper of theirs points at. Returns how many."""
    # Files first, rows second: a file is only ever stored after its row exists, so every file in
    # this listing that has a paper will find it in the rows read afterwards.
    files = caller.db.list_files(caller.user_id)
    if not files:
        return 0
    wanted = {str(row["storage_path"]) for row in caller.db.own_papers(caller.user_id)}
    strays = [path for path in files if path not in wanted]
    if not strays:
        return 0
    return len(caller.db.remove_files(strays))


def sweep_quietly(caller: SignedIn) -> None:
    """Tidy up on the way past; a failure here must not fail the request it rides on."""
    with contextlib.suppress(SupabaseError):
        sweep(caller)


def create_upload(caller: SignedIn, request: IntentRequest) -> IntentResponse:
    file_problem = check_file(request.file_name, request.size, request.content_type)
    if file_problem:
        raise api_error(file_problem)

    sweep_quietly(caller)
    db = caller.db
    collection = db.own_collection(caller.user_id) or db.create_collection(caller.user_id)

    # This check gives a readable answer early. The one that cannot be raced or skipped is the
    # database trigger, which refuses the insert below with the same codes.
    held = [int(row["file_size_bytes"]) for row in db.own_papers(caller.user_id)]
    library_problem = check_library(held, request.size)
    if library_problem:
        raise api_error(library_problem)

    paper_id = str(uuid.uuid4())
    path = f"{caller.user_id}/{paper_id}.pdf"
    inserted = db.insert_paper(
        {
            "id": paper_id,
            "collection_id": collection,
            "storage_path": path,
            "original_filename": request.file_name,
            "file_size_bytes": request.size,
            "status": "uploading",
        }
    )
    if inserted.status == 409:
        refusal = _DATABASE_REFUSALS.get(error_message(inserted))
        if refusal:
            raise api_error(refusal)
    if inserted.status != 201:
        raise SupabaseError(f"the paper was not created: {inserted.status}")

    try:
        url = db.signed_upload_url(path)
    except SupabaseError:
        # Without a URL the row can never get its file, and it would count against the limits.
        db.delete_paper(paper_id)
        raise
    return IntentResponse(paper_id=paper_id, upload_url=url)


class PaperStatus(BaseModel):
    paper_id: str
    status: str


def complete(caller: SignedIn, paper_id: str) -> PaperStatus:
    db = caller.db
    paper = db.own_paper(caller.user_id, paper_id)
    if paper is None:
        raise api_error("paper_not_found")
    if paper["status"] != "uploading":
        # Already completed, or further along: saying so again is harmless.
        return PaperStatus(paper_id=paper_id, status=str(paper["status"]))
    if not db.file_exists(str(paper["storage_path"])):
        raise api_error("file_missing")
    # The database checks the file again and queues the parse job in the same transaction.
    if db.mark_uploaded(paper_id):
        return PaperStatus(paper_id=paper_id, status="uploaded")
    # Another request got there between the read and the write.
    current = db.own_paper(caller.user_id, paper_id)
    if current is None:
        raise api_error("paper_not_found")
    return PaperStatus(paper_id=paper_id, status=str(current["status"]))


@router.post("/uploads/{paper_id}/complete")
def upload_complete(paper_id: uuid.UUID, caller: CurrentUser) -> PaperStatus:
    """After the browser has stored the file: check it is there and queue it for processing."""
    try:
        return complete(caller, str(paper_id))
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error


class Deleted(BaseModel):
    paper_id: str
    #: False if the paper is gone but its file could not be removed yet (it will be swept).
    file_removed: bool


class Swept(BaseModel):
    removed: int


def delete(caller: SignedIn, paper_id: str) -> Deleted:
    db = caller.db
    paper = db.own_paper(caller.user_id, paper_id)
    if paper is None or not db.delete_paper(paper_id):
        raise api_error("paper_not_found")
    # The paper is gone from here on: whatever happens to the file, report the deletion.
    path = str(paper["storage_path"])
    try:
        file_removed = path in db.remove_files([path]) or not db.file_exists(path)
    except SupabaseError:
        file_removed = False
    sweep_quietly(caller)
    return Deleted(paper_id=paper_id, file_removed=file_removed)


@router.delete("/papers/{paper_id}")
def delete_paper(paper_id: uuid.UUID, caller: CurrentUser) -> Deleted:
    """Delete one of the caller's own papers: its row, then its file."""
    try:
        return delete(caller, str(paper_id))
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error


@router.post("/uploads/cleanup")
def upload_cleanup(caller: CurrentUser) -> Swept:
    """Remove files left behind by an interrupted delete or upload."""
    try:
        return Swept(removed=sweep(caller))
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error


@router.post("/uploads/intent", status_code=201)
def upload_intent(request: IntentRequest, caller: CurrentUser) -> IntentResponse:
    """Check the limits, create the paper as "waiting for upload", and return where to put it."""
    try:
        return create_upload(caller, request)
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error

"""The upload flow (ADR 0014): intent -> the browser uploads straight to Storage -> complete.

The file never passes through this API (Vercel caps request bodies at about 4.5 MB). The API
checks the limits, creates the paper's row with the user's own token, and hands back a signed
URL for that one file.
"""

from __future__ import annotations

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


def create_upload(caller: SignedIn, request: IntentRequest) -> IntentResponse:
    file_problem = check_file(request.file_name, request.size, request.content_type)
    if file_problem:
        raise api_error(file_problem)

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


@router.post("/uploads/intent", status_code=201)
def upload_intent(request: IntentRequest, caller: CurrentUser) -> IntentResponse:
    """Check the limits, create the paper as "waiting for upload", and return where to put it."""
    try:
        return create_upload(caller, request)
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error

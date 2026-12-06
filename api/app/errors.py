"""Every refusal the upload endpoints can answer with.

The body is `{"detail": {"code": ..., "message": ...}}`. The code is the contract: the web app
chooses its own wording by it. The message is a plain fallback for anyone calling the API.
"""

from __future__ import annotations

from typing import Literal, get_args

from fastapi import HTTPException

from litlens_core.uploads import FileProblem, LibraryProblem

ErrorCode = (
    FileProblem
    | LibraryProblem
    | Literal[
        "not_signed_in",
        "anonymous_not_allowed",
        "paper_not_found",
        "file_missing",
        "file_larger_than_declared",
        "supabase_unavailable",
        "not_configured",
        "provider_exhausted",
        "provider_unavailable",
    ]
)

ERRORS: dict[str, tuple[int, str]] = {
    "not_signed_in": (401, "Sign in to do this."),
    "anonymous_not_allowed": (403, "Uploading needs a Google account."),
    "invalid_file_name": (422, "The file name is empty or longer than 255 characters."),
    "not_a_pdf": (415, "Only PDF files can be uploaded."),
    "file_empty": (422, "The file is empty."),
    "file_too_large": (413, "The file is larger than 20 MB."),
    "paper_limit_reached": (409, "Your library already holds 30 papers."),
    "storage_limit_reached": (409, "This file would take your library over 50 MB."),
    "paper_not_found": (404, "There is no such paper in your library."),
    "file_missing": (409, "The file has not arrived in storage."),
    "file_larger_than_declared": (
        413,
        "The stored file is larger than the upload said it would be, so it was removed.",
    ),
    "supabase_unavailable": (502, "The library could not be reached. Try again."),
    "not_configured": (503, "Uploads are not configured."),
    # Every model's free quota is spent (open item 8). The same user-facing path as the global
    # ceiling (D24c): live questions wait, precomputed demo answers keep working. Its own code,
    # so a drained provider is told apart from our own ceiling in logs and tuning.
    "provider_exhausted": (429, "The AI service is out of capacity for now. Try again later."),
    "provider_unavailable": (503, "The AI service is not answering. Try again in a moment."),
}


def all_codes() -> set[str]:
    """Every member of ErrorCode, so a test can require a status and message for each."""
    codes: set[str] = set()
    for part in get_args(ErrorCode):
        codes.update(get_args(part))
    return codes


def api_error(code: ErrorCode) -> HTTPException:
    status, message = ERRORS[code]
    return HTTPException(status_code=status, detail={"code": code, "message": message})

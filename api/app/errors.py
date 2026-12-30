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
        "provider_busy",
        "provider_unavailable",
        # Questions (slice 2.3).
        "question_empty",
        "question_too_long",
        "allowance_spent",
        "ceiling_reached",
        "library_needs_account",
        "search_unavailable",
        "ai_not_configured",
        # @-mentions (slice 2.8).
        "too_many_papers",
        "paper_not_ready",
        "paper_not_in_library",
        # Topics (D40).
        "topic_not_found",
        # Guardrails (slice 2.7).
        "processing_full",
        "libraries_full",
        "student_limit_reached",
        "question_in_flight",
        # Delete my account (slice 4.4).
        "confirmation_needed",
        "sign_in_again",
        # Find papers (D44).
        "paper_query_invalid",
        "searches_spent",
        "sources_unavailable",
        "result_unknown",
        "cannot_add_licence",
        "download_failed",
        "similar_unavailable",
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
    # The per-MINUTE limit: it clears in seconds, so the student is told to try again, not that the
    # day's allowance is gone.
    "provider_busy": (429, "LitLens is busy. Try again in a minute."),
    "provider_unavailable": (503, "The AI service is not answering. Try again in a moment."),
    "question_empty": (422, "Type a question first."),
    "question_too_long": (422, "The question is longer than 500 characters."),
    # record_usage's own refusals (D24). Distinct codes, one shared sentence in the web app.
    "allowance_spent": (429, "No questions are left for today."),
    "ceiling_reached": (429, "Live questions are paused for today."),
    "library_needs_account": (
        403,
        "Your own library needs a Google account. The demo is open to everyone.",
    ),
    "search_unavailable": (502, "Searching the papers failed. Try again."),
    "ai_not_configured": (503, "Questions are not set up on this site."),
    "too_many_papers": (422, "Ask about at most 5 papers at a time."),
    "paper_not_ready": (409, "One of the chosen papers isn't ready yet."),
    "paper_not_in_library": (404, "One of the chosen papers is not in this library."),
    "topic_not_found": (404, "That topic no longer exists. Reload the page."),
    # The monthly and library caps (D39). None says how many are left.
    "processing_full": (409, "Processing is full this month. Uploads open again next month."),
    "libraries_full": (409, "LitLens has no room for another library at the moment."),
    "student_limit_reached": (
        409,
        "You have reached this month's limit of 40 processed papers. "
        "Uploads open again next month.",
    ),
    "question_in_flight": (429, "Your last question is still being answered."),
    "confirmation_needed": (422, 'Type "delete my account" to confirm.'),
    "sign_in_again": (403, "Sign in again, then delete your account within 15 minutes."),
    "paper_query_invalid": (422, "Type between 3 and 200 characters to search for."),
    "searches_spent": (429, "No paper searches are left for today."),
    "sources_unavailable": (502, "None of the paper sources answered. Try again later."),
    "result_unknown": (404, "That result is not available any more. Search again."),
    "cannot_add_licence": (
        409,
        "This paper's licence does not allow LitLens to keep a copy. Open it at its source.",
    ),
    "download_failed": (502, "The paper could not be downloaded. Open it at its source instead."),
    "similar_unavailable": (409, "Similar papers are not available for this paper."),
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

"""Whether an upload is allowed (R4). Pure functions, shared by the API and later the worker.

Each check returns a short code naming what is wrong, or None. The codes are part of the API:
the web app turns them into sentences, and the database trigger raises the two library codes
(supabase/migrations/20261204130200_upload_limits.sql).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from litlens_core.limits import MAX_FILE_BYTES, MAX_PAPERS, MAX_STUDENT_BYTES

PDF_TYPE = "application/pdf"
MAX_FILE_NAME_LENGTH = 255

FileProblem = Literal["invalid_file_name", "not_a_pdf", "file_empty", "file_too_large"]
LibraryProblem = Literal["paper_limit_reached", "storage_limit_reached"]


def check_file(name: str, size: int, content_type: str) -> FileProblem | None:
    """What is wrong with one file, judged on what the browser says about it.

    The contents are not read here. The Storage bucket refuses other content types and files
    over the per-file limit; whether it really is a PDF is the parser's job (slice 1.2).
    """
    if not name.strip() or len(name) > MAX_FILE_NAME_LENGTH or "\x00" in name:
        return "invalid_file_name"
    if content_type != PDF_TYPE or not name.lower().endswith(".pdf"):
        return "not_a_pdf"
    if size <= 0:
        return "file_empty"
    if size > MAX_FILE_BYTES:
        return "file_too_large"
    return None


def check_library(held_sizes: Sequence[int], new_size: int) -> LibraryProblem | None:
    """Whether a student already holding papers of these sizes may add one of `new_size`."""
    if len(held_sizes) >= MAX_PAPERS:
        return "paper_limit_reached"
    if sum(held_sizes) + new_size > MAX_STUDENT_BYTES:
        return "storage_limit_reached"
    return None

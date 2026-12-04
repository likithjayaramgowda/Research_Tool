"""How a processing attempt can end other than in success."""

from __future__ import annotations

from typing import Literal, get_args

#: Stored in papers.error; the web app turns each into a sentence
#: (apps/web/src/lib/uploads/processing.ts, which a test keeps in step with this list).
Reason = Literal[
    "too_many_pages",
    "no_text_layer",
    "encrypted_pdf",
    "corrupt_pdf",
    "file_missing",
    "file_larger_than_declared",
    "no_text",
    "processing_failed",
]
REASONS: tuple[str, ...] = get_args(Reason)


class RefusedError(Exception):
    """This paper can never be processed. Trying again would change nothing."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason)
        self.reason: Reason = reason


class PaperGoneError(Exception):
    """The paper was deleted while (or before) we worked on it. Nothing is left to do."""

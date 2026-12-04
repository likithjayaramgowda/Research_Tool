"""The checks made before any costly parsing: can this PDF be read at all (R4)?"""

# pypdfium2 is only partly typed.
# pyright: reportUnknownMemberType=false

# pypdfium2 ships no type stubs, and its document object is passed on as it is.
# ruff: noqa: ANN401
# pyright: reportMissingTypeStubs=false

from __future__ import annotations

from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from litlens_core.limits import MAX_PAGES
from litlens_worker.errors import RefusedError

#: A page with fewer characters than this has, in effect, no text layer.
MIN_PAGE_CHARS = 50
#: At least this share of pages must have one. Scans fail; papers with a few figure-only pages
#: pass.
MIN_TEXT_PAGE_SHARE = 0.5


def open_pdf(data: bytes) -> Any:
    """The PDF, or a refusal saying why it cannot be opened."""
    try:
        return pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        if getattr(error, "err_code", None) == pdfium_c.FPDF_ERR_PASSWORD:
            raise RefusedError("encrypted_pdf") from error
        raise RefusedError("corrupt_pdf") from error


def check_pdf(data: bytes, max_pages: int = MAX_PAGES) -> int:
    """The page count of a PDF we are willing to parse; otherwise raises `RefusedError`.

    A PDF locked only against printing or copying opens without a password and is accepted.
    """
    document = open_pdf(data)
    try:
        pages = len(document)
        if pages == 0:
            raise RefusedError("corrupt_pdf")
        if pages > max_pages:
            raise RefusedError("too_many_pages")
        with_text = 0
        for index in range(pages):
            try:
                text: str = document[index].get_textpage().get_text_range()
            except pdfium.PdfiumError as error:
                raise RefusedError("corrupt_pdf") from error
            if len("".join(text.split())) >= MIN_PAGE_CHARS:
                with_text += 1
        if with_text < pages * MIN_TEXT_PAGE_SHARE:
            raise RefusedError("no_text_layer")
        return pages
    finally:
        document.close()

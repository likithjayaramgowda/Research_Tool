"""Free to read is not free to copy (D44): a paper may be added only when the licence of the exact
copy we download is CC BY, CC BY-SA or CC0. Unknown, non-commercial, no-derivatives, "other" and
"publisher specific" all mean no."""

from __future__ import annotations

import re

#: The only licences that allow a copy.
ADDABLE = frozenset({"cc-by", "cc-by-sa", "cc0"})

_ARXIV_URL = re.compile(
    r"^https?://(?:www\.)?creativecommons\.org/licenses/(by|by-sa|by-nc|by-nd|by-nc-sa|by-nc-nd)/"
    r"[0-9.]+/?$",
    re.IGNORECASE,
)
_CC0_URLS = (
    "https://creativecommons.org/publicdomain/zero/1.0",
    "https://creativecommons.org/share-your-work/public-domain/cc0",
)


def normalise_licence(raw: str | None) -> str | None:
    """A licence name from a source as one of "cc-by", "cc-by-sa", "cc0", or whatever else it is
    called in lower case ("cc-by-nc", "other-oa"...); None when there is none."""
    if raw is None or not raw.strip():
        return None
    value = raw.strip().lower().replace("_", "-").replace(" ", "-")
    if value in ("cc0", "cc0-1.0", "cc-zero"):
        return "cc0"
    return value


def arxiv_licence(url: str | None) -> str | None:
    """The licence in arXiv's own record, which holds a Creative Commons URL when the author chose
    one. arXiv's own "non-exclusive distribution" licence is not one that allows a copy."""
    if url is None or not url.strip():
        return None
    text = url.strip()
    found = _ARXIV_URL.match(text)
    if found:
        return f"cc-{found.group(1).lower()}"
    if text.lower().rstrip("/").replace("http://", "https://") in _CC0_URLS:
        return "cc0"
    return "arxiv-nonexclusive" if "arxiv.org/licenses/" in text.lower() else text.lower()


def can_add(licence: str | None) -> bool:
    """May a paper with this (already normalised) licence be copied into a library?"""
    return licence in ADDABLE

"""The same paper from two sources is one result (D44): by DOI, then arXiv ID without its version,
then normalised title plus year."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace

from .types import PaperResult

_VERSION = re.compile(r"v\d+$", re.IGNORECASE)


def title_key(title: str | None, year: int | None) -> str | None:
    """A title as it is compared: letters and digits only, lower case, no accents; with the year.
    None when there is no title (such results are never merged by title)."""
    if not title:
        return None
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", " ", plain.lower()).strip()
    return f"{words}|{year}" if words else None


def doi_key(doi: str | None) -> str | None:
    if not doi:
        return None
    value = doi.strip().lower()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        value = value.removeprefix(prefix)
    return value or None


def arxiv_key(arxiv_id: str | None) -> str | None:
    if not arxiv_id:
        return None
    value = arxiv_id.strip().lower().removeprefix("arxiv:")
    return _VERSION.sub("", value) or None


def _keys(r: PaperResult) -> list[str]:
    keys = [
        ("doi", doi_key(r.doi)),
        ("arxiv", arxiv_key(r.arxiv_id)),
        ("title", title_key(r.title, r.year)),
    ]
    return [f"{kind}:{value}" for kind, value in keys if value]


def _join(first: PaperResult, other: PaperResult) -> PaperResult:
    """One result from two: the first's values where it has them, the other's to fill gaps."""
    return replace(
        first,
        title=first.title or other.title,
        authors=first.authors or other.authors,
        year=first.year or other.year,
        abstract=first.abstract or other.abstract,
        venue=first.venue or other.venue,
        doi=first.doi or other.doi,
        arxiv_id=first.arxiv_id or other.arxiv_id,
        source_link=first.source_link or other.source_link,
        has_pdf=first.has_pdf or other.has_pdf,
        routes=first.routes + tuple(r for r in other.routes if r not in first.routes),
    )


def dedupe(results: Iterable[PaperResult]) -> list[PaperResult]:
    """Merge results that are the same paper, in the order the first of each appeared."""
    merged: list[PaperResult] = []
    seen: dict[str, int] = {}
    for result in results:
        keys = _keys(result)
        at = next((seen[k] for k in keys if k in seen), None)
        if at is None:
            merged.append(result)
            at = len(merged) - 1
        else:
            merged[at] = _join(merged[at], result)
        for key in _keys(merged[at]):
            seen.setdefault(key, at)
    return merged


def mark_in_topic(
    results: Sequence[PaperResult], held: Iterable[Mapping[str, object]]
) -> list[PaperResult]:
    """Set `in_topic` on results already in the student's topic. `held` are the topic's papers:
    each with optional "doi", "arxiv_id", "title" and "year"."""
    have: set[str] = set()
    for paper in held:
        year = paper.get("year")
        probe = PaperResult(
            title=str(paper["title"]) if paper.get("title") else None,
            year=int(year) if isinstance(year, int) else None,
            doi=str(paper["doi"]) if paper.get("doi") else None,
            arxiv_id=str(paper["arxiv_id"]) if paper.get("arxiv_id") else None,
        )
        have.update(_keys(probe))
    return [replace(r, in_topic=bool(have & set(_keys(r)))) for r in results]

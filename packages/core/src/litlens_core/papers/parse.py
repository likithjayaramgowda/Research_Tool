"""Reading each source's answer into the common result (D44). Pure: the text is given.

Checked against each source's own documentation on 2026-12-30 (see ADR 0030). Anything a
source leaves out stays empty. Links are never copied from an answer: they are built from ids.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Sequence
from typing import Any, cast

from .hosts import clean_host
from .licence import arxiv_licence, normalise_licence
from .types import PaperResult, Route

#: The most XML read from arXiv. Search pages are far smaller; more is refused.
MAX_XML_CHARS = 2_000_000
_ARXIV_IN_URL = re.compile(
    r"arxiv\.org/(?:abs|pdf)/([^?#\s]+?)(?:\.pdf)?(?:v\d+)?(?:[?#].*)?$", re.I
)
_ARXIV_DOI = re.compile(r"^10\.48550/arxiv\.(.+)$", re.I)
_ATOM = "{http://www.w3.org/2005/Atom}"
_ARX = "{http://arxiv.org/schemas/atom}"


def _obj(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return cast("list[Any]", value) if isinstance(value, list) else []


def _text(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return " ".join(value.split())
    return None


def _year(value: object) -> int | None:
    return value if isinstance(value, int) and 1000 <= value <= 3000 else None


def _doi(value: object) -> str | None:
    text = _text(value)
    if text is None:
        return None
    for prefix in ("https://doi.org/", "http://doi.org/", "doi:"):
        if text.lower().startswith(prefix):
            return text[len(prefix) :].lower()
    return text.lower()


def abstract_from_index(index: object) -> str | None:
    """OpenAlex ships an abstract as {word: [positions]}; put the words back in order."""
    words: dict[int, str] = {}
    for word, places in _obj(index).items():
        for place in _list(places):
            if isinstance(place, int) and 0 <= place < 100_000:
                words[place] = str(word)
    return _text(" ".join(words[i] for i in sorted(words))) if words else None


def arxiv_id_from(urls: Sequence[object], doi: str | None) -> str | None:
    """An arXiv id found in any of these addresses, or in an arXiv DOI (10.48550/arXiv.<id>)."""
    for url in urls:
        found = _ARXIV_IN_URL.search(url) if isinstance(url, str) else None
        if found:
            return found.group(1).lower()
    match = _ARXIV_DOI.match(doi or "")
    return re.sub(r"v\d+$", "", match.group(1).lower()) if match else None


def parse_openalex(body: Mapping[str, Any]) -> list[PaperResult]:
    """Works from an OpenAlex search. A licence is on the location, so the one on the best open
    location (the copy the content service holds) is what counts."""
    out: list[PaperResult] = []
    for work in map(_obj, _list(body.get("results"))):
        found = re.fullmatch(r"https://openalex\.org/(W\d{1,12})", str(work.get("id") or ""))
        if found is None:
            continue
        short = found.group(1)
        best = _obj(work.get("best_oa_location"))
        primary = _obj(work.get("primary_location"))
        locations = [_obj(x) for x in _list(work.get("locations"))]
        urls = [
            loc.get(k)
            for loc in (best, primary, *locations)
            for k in ("landing_page_url", "pdf_url")
        ]
        doi = _doi(work.get("doi"))
        authors = tuple(
            name
            for a in map(_obj, _list(work.get("authorships")))
            if (name := _text(_obj(a.get("author")).get("display_name")))
        )
        venue = _text(_obj(primary.get("source")).get("display_name"))
        out.append(
            PaperResult(
                title=_text(work.get("title") or work.get("display_name")),
                authors=authors,
                year=_year(work.get("publication_year")),
                abstract=abstract_from_index(work.get("abstract_inverted_index")),
                venue=venue,
                doi=doi,
                arxiv_id=arxiv_id_from(urls, doi),
                source_link=f"https://openalex.org/{short}",
                has_pdf=bool(_obj(work.get("has_content")).get("pdf")),
                routes=(
                    Route(
                        "openalex",
                        short,
                        normalise_licence(_text(best.get("license"))),
                        clean_host(best.get("pdf_url")) or clean_host(best.get("landing_page_url")),
                    ),
                ),
            )
        )
    return out


def _safe_xml(text: str) -> ET.Element | None:
    """The root of an XML text, or None if it is too large, declares entities, or is not XML."""
    if len(text) > MAX_XML_CHARS or "<!DOCTYPE" in text.upper() or "<!ENTITY" in text.upper():
        return None
    try:
        return ET.fromstring(text)
    except ET.ParseError:
        return None


def parse_arxiv(text: str) -> list[PaperResult]:
    """Entries of an arXiv API answer (Atom). It carries no licence: that comes from arXiv's own
    record, asked for separately, only for a paper about to be added."""
    root = _safe_xml(text)
    if root is None:
        return []
    out: list[PaperResult] = []
    for entry in root.iter(f"{_ATOM}entry"):
        found = _ARXIV_IN_URL.search(entry.findtext(f"{_ATOM}id") or "")
        if not found:
            continue
        sid = found.group(1).lower()
        published = entry.findtext(f"{_ATOM}published") or ""
        year = int(published[:4]) if published[:4].isdigit() else None
        out.append(
            PaperResult(
                title=_text(entry.findtext(f"{_ATOM}title")),
                authors=tuple(
                    n
                    for a in entry.findall(f"{_ATOM}author")
                    if (n := _text(a.findtext(f"{_ATOM}name")))
                ),
                year=_year(year),
                abstract=_text(entry.findtext(f"{_ATOM}summary")),
                venue=_text(entry.findtext(f"{_ARX}journal_ref")),
                doi=_doi(entry.findtext(f"{_ARX}doi")),
                arxiv_id=sid,
                source_link=f"https://arxiv.org/abs/{sid}",
                has_pdf=True,
                routes=(Route("arxiv", sid, None),),
            )
        )
    return out


def parse_arxiv_licence(text: str) -> str | None:
    """The licence in arXiv's own record (OAI-PMH, format "arXiv"), as "cc-by", "cc0" and so on;
    None when the record has no licence element or no record came back."""
    root = _safe_xml(text)
    if root is None:
        return None
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "license":
            return arxiv_licence(element.text)
    return None


def parse_semantic_scholar(body: Mapping[str, Any]) -> list[PaperResult]:
    """Recommended papers. Semantic Scholar is used to find papers, never to fetch their files."""
    out: list[PaperResult] = []
    for paper in map(_obj, _list(body.get("recommendedPapers") or body.get("data"))):
        pid = str(paper.get("paperId") or "")
        if not re.fullmatch(r"[0-9a-f]{40}", pid):
            continue
        ids = _obj(paper.get("externalIds"))
        arxiv = _text(ids.get("ArXiv"))
        out.append(
            PaperResult(
                title=_text(paper.get("title")),
                authors=tuple(
                    n for a in map(_obj, _list(paper.get("authors"))) if (n := _text(a.get("name")))
                ),
                year=_year(paper.get("year")),
                abstract=_text(paper.get("abstract")),
                venue=_text(paper.get("venue")),
                doi=_doi(ids.get("DOI")),
                arxiv_id=re.sub(r"v\d+$", "", arxiv.lower()) if arxiv else None,
                source_link=f"https://www.semanticscholar.org/paper/{pid}",
                has_pdf=False,
                routes=(Route("semanticscholar", pid, None),),
            )
        )
    return out

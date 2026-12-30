"""The three scholarly sources (D44), each as a few small functions over an injected `Fetch`.

OpenAlex is the main search; arXiv is the fallback (and the record for arXiv papers); Semantic
Scholar finds similar papers and is never used to fetch a file. Every address is built here from
fixed hosts, with the student's words URL-encoded: nothing from a response is ever followed.
Nothing here logs a URL or a query: both can hold a key or the student's words.

CORE and PubMed Central can be added later as more functions of this kind returning
`PaperResult`s; the caller (find_papers.py) only knows the shape of the result.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from typing import Any, cast
from urllib.parse import quote, urlencode

from app.fetch import Fetch, FetchError
from litlens_core.papers import PaperResult, parse_result_id
from litlens_core.papers.parse import (
    parse_arxiv,
    parse_arxiv_licence,
    parse_openalex,
    parse_semantic_scholar,
)
from litlens_core.papers.types import SourceName

#: A few seconds each (D44): a slow source must not hold the student's search up.
SEARCH_TIMEOUT = 4.0
RESULTS = 10
MAX_ANSWER_BYTES = 1_500_000

OPENALEX = "https://api.openalex.org"
OPENALEX_CONTENT = "https://content.openalex.org"
ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_OAI = "https://oaipmh.arxiv.org/oai"
ARXIV_PDF = "https://arxiv.org/pdf"
SEMANTIC_SCHOLAR = "https://api.semanticscholar.org/recommendations/v1/papers/forpaper"

_OPENALEX_FIELDS = (
    "id,doi,title,display_name,publication_year,authorships,abstract_inverted_index,"
    "primary_location,best_oa_location,locations,has_content"
)
_S2_FIELDS = "title,authors,year,abstract,venue,externalIds"

#: A way to wait for a turn at a source: True once it is our turn, False if the line is too long.
Turn = Callable[[SourceName], bool]


class SourceFailedError(Exception):
    """The source did not give a usable answer: say which one answered, or that none did."""


def _json(body: bytes) -> Mapping[str, Any]:
    try:
        parsed: object = json.loads(body)
    except ValueError as error:
        raise SourceFailedError("not JSON") from error
    if not isinstance(parsed, dict):
        raise SourceFailedError("not an object")
    return cast(dict[str, Any], parsed)


def _get(
    fetch: Fetch, url: str, headers: Mapping[str, str], source: SourceName, turn: Turn
) -> bytes:
    if not turn(source):
        raise SourceFailedError("the line at this source is too long")
    try:
        got = fetch("GET", url, headers, SEARCH_TIMEOUT, MAX_ANSWER_BYTES)
    except FetchError as error:
        raise SourceFailedError(str(error)) from error
    if got.status != 200:
        raise SourceFailedError(f"status {got.status}")
    return got.body


def _auth(key: str | None) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"} if key else {}


# ── OpenAlex ────────────────────────────────────────────────────────────────────────────────
# The filter for "Only papers I can add here": the licence on the copy the content service holds
# (best_oa_location, the one the parser reads) is one of the three we accept.
OPEN_FILTER = "best_oa_location.license:cc-by|cc-by-sa|cc0"


def search_openalex(
    query: str, fetch: Fetch, key: str | None, turn: Turn, only_open: bool = False
) -> list[PaperResult]:
    wanted = {"search": query, "per_page": RESULTS, "select": _OPENALEX_FIELDS}
    if only_open:
        wanted["filter"] = OPEN_FILTER
    params = urlencode(wanted)
    body = _get(fetch, f"{OPENALEX}/works?{params}", _auth(key), "openalex", turn)
    return parse_openalex(_json(body))


def lookup_openalex(short_id: str, fetch: Fetch, key: str | None, turn: Turn) -> PaperResult | None:
    """The record for one work (the add step looks the paper up again, never trusting a cache)."""
    if parse_result_id(f"openalex:{short_id}") is None:
        return None
    params = urlencode({"select": _OPENALEX_FIELDS})
    body = _get(fetch, f"{OPENALEX}/works/{short_id}?{params}", _auth(key), "openalex", turn)
    found = parse_openalex({"results": [_json(body)]})
    return found[0] if found else None


def openalex_pdf_url(short_id: str, key: str) -> str | None:
    """The content service's address for a work's PDF (it needs the key); None for a bad id."""
    if parse_result_id(f"openalex:{short_id}") is None:
        return None
    return f"{OPENALEX_CONTENT}/works/{short_id}.pdf?{urlencode({'api_key': key})}"


# ── arXiv ───────────────────────────────────────────────────────────────────────────────────
def arxiv_terms(query: str) -> str:
    """Words joined by AND, each limited to letters, digits and a few joiners, so what the student
    typed cannot add arXiv query syntax."""
    words = [w for w in re.findall(r"[\w\-.]{1,40}", query) if w]
    return " AND ".join(f"all:{w}" for w in words[:12])


def search_arxiv(query: str, fetch: Fetch, turn: Turn) -> list[PaperResult]:
    terms = arxiv_terms(query)
    if not terms:
        return []
    params = urlencode({"search_query": terms, "max_results": RESULTS})
    body = _get(fetch, f"{ARXIV_API}?{params}", {}, "arxiv", turn)
    return parse_arxiv(body.decode("utf-8", "replace"))


def lookup_arxiv(arxiv_id: str, fetch: Fetch, turn: Turn) -> PaperResult | None:
    if parse_result_id(f"arxiv:{arxiv_id}") is None:
        return None
    body = _get(fetch, f"{ARXIV_API}?{urlencode({'id_list': arxiv_id})}", {}, "arxiv", turn)
    found = parse_arxiv(body.decode("utf-8", "replace"))
    return found[0] if found else None


def arxiv_licence_of(arxiv_id: str, fetch: Fetch, turn: Turn) -> str | None:
    """The licence in arXiv's own record, as "cc-by" and so on; None when it says none."""
    if parse_result_id(f"arxiv:{arxiv_id}") is None:
        return None
    params = urlencode(
        {
            "verb": "GetRecord",
            "identifier": f"oai:arXiv.org:{arxiv_id}",
            "metadataPrefix": "arXiv",
        }
    )
    body = _get(fetch, f"{ARXIV_OAI}?{params}", {}, "arxiv", turn)
    return parse_arxiv_licence(body.decode("utf-8", "replace"))


def arxiv_pdf_url(arxiv_id: str) -> str | None:
    if parse_result_id(f"arxiv:{arxiv_id}") is None:
        return None
    return f"{ARXIV_PDF}/{quote(arxiv_id, safe='/')}"


# ── Semantic Scholar ────────────────────────────────────────────────────────────────────────
def similar_papers(
    doi: str | None, arxiv_id: str | None, fetch: Fetch, key: str, turn: Turn
) -> list[PaperResult]:
    """Papers like this one. Only an identifier that came from our own record is sent."""
    if arxiv_id:
        ident = f"ARXIV:{arxiv_id}"
    elif doi:
        ident = f"DOI:{doi}"
    else:
        return []
    params = urlencode({"fields": _S2_FIELDS, "limit": RESULTS})
    url = f"{SEMANTIC_SCHOLAR}/{quote(ident, safe=':')}?{params}"
    body = _get(fetch, url, {"x-api-key": key}, "semanticscholar", turn)
    return parse_semantic_scholar(_json(body))

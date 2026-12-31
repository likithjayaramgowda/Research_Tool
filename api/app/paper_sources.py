"""The two scholarly sources (D44), each as a few small functions over an injected `Fetch`.

OpenAlex is the main search and also finds similar papers (by meaning); arXiv is the fallback (and
the record for arXiv papers). Every address is built here from
fixed hosts, with the student's words URL-encoded: nothing from a response is ever followed.
Nothing here logs a URL or a query: both can hold a key or the student's words.

CORE and PubMed Central can be added later as more functions of this kind returning
`PaperResult`s; the caller (find_papers.py) only knows the shape of the result.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from typing import Any, Literal, cast
from urllib.parse import quote, urlencode

from app.fetch import Fetch, FetchError
from litlens_core.papers import PaperResult, parse_result_id
from litlens_core.papers.parse import (
    parse_arxiv,
    parse_arxiv_licence,
    parse_openalex,
)

#: A few seconds each (D44): a slow source must not hold the student's search up.
SEARCH_TIMEOUT = 4.0
RESULTS = 10
MAX_ANSWER_BYTES = 1_500_000

OPENALEX = "https://api.openalex.org"
OPENALEX_CONTENT = "https://content.openalex.org"
ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_OAI = "https://oaipmh.arxiv.org/oai"
ARXIV_PDF = "https://arxiv.org/pdf"

_OPENALEX_FIELDS = (
    "id,doi,title,display_name,publication_year,authorships,abstract_inverted_index,"
    "primary_location,best_oa_location,locations,has_content"
)

#: Where a call waits for its turn. OpenAlex's meaning search has its own line: it is allowed one
#: request a second, while its other calls are allowed many.
GateName = Literal["openalex", "arxiv", "openalex_semantic"]

#: A way to wait for a turn: True once it is our turn, False if the line is too long.
Turn = Callable[[GateName], bool]


class SourceFailedError(Exception):
    """The source did not give a usable answer: say which one answered, or that none did.
    `status` is the HTTP status when the source did answer, so a caller can tell "unknown paper"
    (404) and "daily budget spent" (402, 429) from a source that is down."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _json(body: bytes) -> Mapping[str, Any]:
    try:
        parsed: object = json.loads(body)
    except ValueError as error:
        raise SourceFailedError("not JSON") from error
    if not isinstance(parsed, dict):
        raise SourceFailedError("not an object")
    return cast(dict[str, Any], parsed)


def _get(fetch: Fetch, url: str, headers: Mapping[str, str], source: GateName, turn: Turn) -> bytes:
    if not turn(source):
        raise SourceFailedError("the line at this source is too long")
    try:
        got = fetch("GET", url, headers, SEARCH_TIMEOUT, MAX_ANSWER_BYTES)
    except FetchError as error:
        raise SourceFailedError(str(error)) from error
    if got.status != 200:
        raise SourceFailedError(f"status {got.status}", got.status)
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


# ── Similar papers (OpenAlex) ───────────────────────────────────────────────────────────────
_DOI_SHAPE = re.compile(r"10\.\d{4,9}/[^\s?#]{1,200}")
#: Longest text sent to OpenAlex's meaning search: its limit for a free key is 1,500 characters.
SEMANTIC_CHARS = 1_400


def similar_candidates(doi: str | None, arxiv_id: str | None) -> list[str]:
    """The DOIs to try for one of the student's papers, best first. An arXiv paper has an arXiv DOI
    (10.48550/arXiv.<id>) that OpenAlex knows, and it is tried before the DOI in the PDF, which
    can be a template's placeholder. Only values that came from our own record, and only in the
    shape of a DOI, are ever put in an address."""
    found: list[str] = []
    if arxiv_id and parse_result_id(f"arxiv:{arxiv_id}"):
        found.append(f"10.48550/arxiv.{arxiv_id}")
    if doi and _DOI_SHAPE.fullmatch(doi):
        found.append(doi.lower())
    return found


def lookup_openalex_doi(doi: str, fetch: Fetch, key: str | None, turn: Turn) -> PaperResult | None:
    """OpenAlex's record for a DOI (one lookup is free). None: it does not know the paper."""
    if not _DOI_SHAPE.fullmatch(doi):
        return None
    params = urlencode({"select": _OPENALEX_FIELDS})
    url = f"{OPENALEX}/works/doi:{quote(doi, safe='/')}?{params}"
    try:
        body = _get(fetch, url, _auth(key), "openalex", turn)
    except SourceFailedError as error:
        if error.status == 404:
            return None
        raise
    found = parse_openalex({"results": [_json(body)]})
    return found[0] if found else None


def semantic_query(paper: PaperResult) -> str | None:
    """Title and abstract, cut to what the meaning search takes; None without a title."""
    if not paper.title:
        return None
    return f"{paper.title}. {paper.abstract or ''}".strip()[:SEMANTIC_CHARS]


def similar_openalex(
    paper: PaperResult, fetch: Fetch, key: str | None, turn: Turn
) -> list[PaperResult]:
    """Papers closest in meaning to this one (OpenAlex's `search.semantic`, $0.001 a call). One
    more result is asked for because the paper can come back as itself."""
    query = semantic_query(paper)
    if query is None:
        return []
    params = urlencode(
        {"search.semantic": query, "per_page": RESULTS + 1, "select": _OPENALEX_FIELDS}
    )
    body = _get(fetch, f"{OPENALEX}/works?{params}", _auth(key), "openalex_semantic", turn)
    return parse_openalex(_json(body))

"""The shared cache of searches (D44): what is stored, and how a stored row is trusted.

Anyone signed in may write a cache row (the API holds no service-role key, D22), so a row is only
believed if it carries a signature made with a secret only the API knows. A row that does not
check is treated as if it were not there. A cached result is also rebuilt, not trusted: links are
made again from the ids, and an id that is not the right shape drops the whole result.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any, cast

from .hosts import clean_host
from .types import PaperResult, Route, parse_result_id

#: A cached search is used for a day, as arXiv's terms ask (the same query at most once a day).
CACHE_SECONDS = 24 * 60 * 60
MAX_QUERY_KEY = 200

_LINKS = {
    "openalex": "https://openalex.org/{}",
    "arxiv": "https://arxiv.org/abs/{}",
    "semanticscholar": "https://www.semanticscholar.org/paper/{}",
}


def query_key(query: str, only_open: bool = False) -> str:
    """The search text in one form: lower case, words separated by single spaces, cut at 200.
    The same words with the open-licence filter on are a different search, so they get their own
    key (a space and a bar cannot end a normal key: the words are trimmed)."""
    key = re.sub(r"\s+", " ", query.casefold()).strip()[:MAX_QUERY_KEY]
    return f"{key} |open" if only_open else key


def source_link(source: str, source_id: str) -> str | None:
    """The canonical page for a record, made from its id, never copied from a response."""
    template = _LINKS.get(source)
    return (
        template.format(source_id)
        if template and parse_result_id(f"{source}:{source_id}")
        else None
    )


def dump(results: list[PaperResult]) -> list[dict[str, Any]]:
    """The results as plain data. `in_topic` is the student's, so it is never stored."""
    return [
        {
            "title": r.title,
            "authors": list(r.authors),
            "year": r.year,
            "abstract": r.abstract,
            "venue": r.venue,
            "doi": r.doi,
            "arxiv_id": r.arxiv_id,
            "has_pdf": r.has_pdf,
            "routes": [[x.source, x.source_id, x.licence, x.copy_host] for x in r.routes],
        }
        for r in results
    ]


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def load(data: object) -> list[PaperResult] | None:
    """Results rebuilt from stored data; None if any part is not what dump writes."""
    if not isinstance(data, list):
        return None
    out: list[PaperResult] = []
    for raw in cast(list[Any], data):
        if not isinstance(raw, dict):
            return None
        item = cast(dict[str, Any], raw)
        routes: list[Route] = []
        for entry in cast(list[Any], item.get("routes") or []):
            # Rows written before the host was kept have three items; they load with no host.
            if not isinstance(entry, list) or len(cast(list[Any], entry)) not in (3, 4):
                return None
            parts = cast(list[Any], entry)
            source, sid, licence = parts[:3]
            host = parts[3] if len(parts) == 4 else None
            parsed = parse_result_id(f"{source}:{sid}")
            if parsed is None or not (licence is None or isinstance(licence, str)):
                return None
            if host is not None and clean_host(f"https://{host}/") != host:
                return None
            routes.append(Route(parsed[0], parsed[1], licence, host))
        if not routes:
            return None
        authors: object = item.get("authors") or []
        year = item.get("year")
        if not isinstance(authors, list):
            return None
        names = cast(list[Any], authors)
        if not all(isinstance(a, str) for a in names):
            return None
        if year is not None and not (isinstance(year, int) and not isinstance(year, bool)):
            return None
        out.append(
            PaperResult(
                title=_text(item.get("title")),
                authors=tuple(str(a) for a in names),
                year=year,
                abstract=_text(item.get("abstract")),
                venue=_text(item.get("venue")),
                doi=_text(item.get("doi")),
                arxiv_id=_text(item.get("arxiv_id")),
                source_link=source_link(routes[0].source, routes[0].source_id),
                has_pdf=item.get("has_pdf") is True,
                routes=tuple(routes),
            )
        )
    return out


def _message(source: str, key: str, data: list[dict[str, Any]]) -> bytes:
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return f"{source}\n{key}\n{body}".encode()


def sign(secret: str, source: str, key: str, data: list[dict[str, Any]]) -> str:
    """HMAC-SHA256 (64 hex characters) over the source, the query key and the data."""
    return hmac.new(secret.encode(), _message(source, key, data), hashlib.sha256).hexdigest()


def verify(secret: str, source: str, key: str, data: list[dict[str, Any]], signature: str) -> bool:
    return hmac.compare_digest(sign(secret, source, key, data), signature)

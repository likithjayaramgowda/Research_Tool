"""Find papers (D44): search the scholarly sources, mark what is already in the topic, and add a
paper whose licence allows a copy to be kept.

What a search never does: use a result to answer a question. A result is a pointer; a paper only
counts after it is in the library and processed like an upload.

Order of a search
  1. validate the words, then charge one `paper_search` (a cached answer still counts);
  2. OpenAlex: the day's cache first (rows are believed only if their signature checks), then the
     live call, after taking a turn in the database (the sources' limits are for the whole site);
  3. if OpenAlex fails or is spent: arXiv in the same way. The answer says which source it was;
  4. if both fail: `sources_unavailable`.

Order of an add (the browser sends only a result id, never an address)
  1. the library has room (count and size), the topic is the student's;
  2. the record is looked up again at its source, and the licence of the exact copy must be CC BY,
     CC BY-SA or CC0 (for an arXiv copy: arXiv's own record decides);
  3. the PDF is downloaded from the fixed host list: no redirect to another host, public
     addresses only, at most 20 MiB, and it must really be a PDF;
  4. the paper is created and its file stored with the student's own token, then completed
     through the same step as an upload, so every upload limit applies.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import urljoin

from fastapi import APIRouter
from pydantic import BaseModel

from app import paper_sources as src
from app.errors import api_error
from app.fetch import Fetch, FetchError, http_fetch
from app.session import AnyCaller, Caller, CurrentUser, SignedIn
from app.supabase import Reply, Row, SupabaseError, UserSupabase, error_code, error_message
from app.uploads import (
    DATABASE_REFUSALS,
    PaperStatus,
    complete,
    discard,
)
from litlens_core.papers import (
    PaperResult,
    Route,
    can_add,
    check_hop,
    check_pdf_url,
    dedupe,
    dump,
    is_arxiv_host,
    load,
    looks_like_pdf,
    mark_in_topic,
    parse_result_id,
    query_key,
    result_id,
    sign,
    source_link,
    verify,
)
from litlens_core.papers.hosts import MAX_HOPS, MAX_PDF_BYTES
from litlens_core.papers.types import SourceName
from litlens_core.uploads import check_library

log = logging.getLogger("litlens.find_papers")
router = APIRouter()

MIN_QUERY, MAX_QUERY = 3, 200
#: The longest a call will wait for its turn at a source, in milliseconds. A line longer than
#: this is refused at once (the database never lets it grow), so a flood cannot hold requests.
LONGEST_WAIT_MS: dict[str, int] = {"openalex": 1000, "arxiv": 6000, "openalex_semantic": 2000}
ABSTRACT_CHARS = 700

OPENALEX_KEY_ENV = "OPENALEX_API_KEY"
CACHE_SECRET_ENV = "PAPER_CACHE_SECRET"


@dataclass(frozen=True)
class Settings:
    """The server's keys. All optional: no OpenAlex key still searches (a smaller daily budget),
    no cache secret turns the cache off."""

    openalex_key: str | None = None
    cache_secret: str | None = None


def settings_from(environ: Mapping[str, str]) -> Settings:
    def get(name: str) -> str | None:
        return environ.get(name, "").strip() or None

    return Settings(get(OPENALEX_KEY_ENV), get(CACHE_SECRET_ENV))


class Wait:
    """Waiting for a turn is done here; tests replace `sleep`."""

    def __init__(self, db: UserSupabase) -> None:
        self.db = db

    def __call__(self, source: src.GateName) -> bool:
        waited = self.db.take_source_turn(source, LONGEST_WAIT_MS[source])
        if waited is None:
            return False
        if waited > 0:
            time.sleep(waited / 1000)
        return True


# ── the answer the browser gets ─────────────────────────────────────────────────────────────
class ResultOut(BaseModel):
    #: What to send back to add this paper: "openalex:W123".
    id: str
    title: str | None
    authors: list[str]
    year: int | None
    abstract: str | None
    venue: str | None
    doi: str | None
    arxiv_id: str | None
    source_link: str | None
    in_topic: bool
    #: True only if a copy may be kept: the "Add to this topic" button shows. The licence is
    #: confirmed again, at the source, when the paper is added.
    can_add: bool
    #: True when the paper is on arXiv and the source calls it open: the browser then asks for
    #: arXiv's own record (POST /papers/check-licence) before showing the button.
    check_licence: bool
    licence: str | None
    found_at: list[str]


class SearchOut(BaseModel):
    results: list[ResultOut]
    answered_by: Literal["openalex", "arxiv"]
    #: True when the first choice did not answer and the fallback did.
    fell_back: bool
    cached: bool
    searches_left: int


def _elsewhere(route: Route) -> bool:
    """Is the copy this route's licence belongs to hosted somewhere other than arXiv? Unknown
    (no host in the record) counts as no: it could be arXiv's copy."""
    return route.copy_host is not None and not is_arxiv_host(route.copy_host)


def _addable(result: PaperResult, settings: Settings) -> Route | None:
    """The route this paper could be added by on OpenAlex's word, if any.

    The rule (owner, 2026-12-31): one click is allowed when the file we download is OpenAlex's
    best open copy, that copy is NOT hosted on arXiv, and its licence is CC BY, CC BY-SA or CC0.
    OpenAlex's licence is the licence of that best copy, and the content service serves that copy
    (checked on ten papers 2026-12-30: nine byte for byte, the tenth with different date
    stamps). A paper whose best copy IS on arXiv (or whose host is not known) is not addable on
    OpenAlex's word: OpenAlex's licence for an arXiv copy often differs from arXiv's own record
    (of six it called CC BY, arXiv agreed on two), so arXiv's record decides, and the browser
    asks for it (`check_licence`). A paper that has an arXiv id but a best copy elsewhere (an ACL
    Anthology paper) is therefore one click, whatever arXiv says about the preprint."""
    for route in result.routes:
        if (
            route.source == "openalex"
            and can_add(route.licence)
            and result.has_pdf
            and (not result.arxiv_id or _elsewhere(route))
        ):
            return route if settings.openalex_key else None
    return None


def _needs_check(result: PaperResult) -> Route | None:
    """The route to check at arXiv: the paper is on arXiv, the source says its copy is open, and
    that copy is arXiv's (or might be): the best copy is not somewhere else."""
    if not result.arxiv_id:
        return None
    return next((r for r in result.routes if can_add(r.licence) and not _elsewhere(r)), None)


def to_out(result: PaperResult, settings: Settings) -> ResultOut:
    route = _addable(result, settings)
    checking = _needs_check(result)
    shown = route or checking or result.first
    abstract = (result.abstract or "")[:ABSTRACT_CHARS] or None
    return ResultOut(
        id=result_id(shown.source, shown.source_id) if shown else "",
        title=result.title,
        authors=list(result.authors),
        year=result.year,
        abstract=abstract,
        venue=result.venue,
        doi=result.doi,
        arxiv_id=result.arxiv_id,
        source_link=result.source_link,
        in_topic=result.in_topic,
        can_add=route is not None and not result.in_topic,
        check_licence=checking is not None and not result.in_topic,
        licence=route.licence if route else None,
        found_at=sorted({r.source for r in result.routes}),
    )


# ── the cache ───────────────────────────────────────────────────────────────────────────────
def cached(db: UserSupabase, settings: Settings, source: str, key: str) -> list[PaperResult] | None:
    """A cached search, if it is there and its signature checks; anything else is a miss."""
    if not settings.cache_secret:
        return None
    try:
        row = db.cache_get(source, key)
    except SupabaseError:
        return None
    if row is None:
        return None
    data: object = row.get("results")
    signature: object = row.get("signature")
    if not isinstance(data, list) or not isinstance(signature, str):
        return None
    rows = cast(list[dict[str, Any]], data)
    if not verify(settings.cache_secret, source, key, rows, signature):
        log.warning("a cached search did not check; ignored")
        return None
    return load(rows)


def keep(
    db: UserSupabase, settings: Settings, source: str, key: str, results: list[PaperResult]
) -> None:
    if not settings.cache_secret:
        return
    data = dump(results)
    with contextlib.suppress(SupabaseError):
        db.cache_put(source, key, data, sign(settings.cache_secret, source, key, data))


# ── searching ───────────────────────────────────────────────────────────────────────────────
def charge_search(db: UserSupabase) -> int:
    reply: Reply = db.record_usage("paper_search")
    if reply.status == 200 and isinstance(reply.body, int) and not isinstance(reply.body, bool):
        return reply.body
    if reply.status == 429 and error_code(reply) == "allowance_spent":
        raise api_error("searches_spent")
    raise SupabaseError(f"the search was not charged: {reply.status}")


def clean_query(raw: str) -> str:
    text = re.sub(r"\s+", " ", raw).strip()
    if not MIN_QUERY <= len(text) <= MAX_QUERY:
        raise api_error("paper_query_invalid")
    return text


def run_search(
    query: str,
    db: UserSupabase,
    settings: Settings,
    fetch: Fetch,
    turn: src.Turn,
    only_open: bool = False,
) -> tuple[list[PaperResult], SourceName, bool, bool]:
    """(results, the source that answered, from the cache, fell back). Raises when none answered.
    With only_open, OpenAlex is asked for open licences; arXiv cannot be asked, so its fallback
    answer is the same as ever (every arXiv paper still waits for arXiv's own record)."""
    key = query_key(query, only_open)
    plans: list[tuple[SourceName, Callable[[], list[PaperResult]]]] = [
        (
            "openalex",
            lambda: src.search_openalex(query, fetch, settings.openalex_key, turn, only_open),
        ),
        ("arxiv", lambda: src.search_arxiv(query, fetch, turn)),
    ]
    for position, (name, live) in enumerate(plans):
        hit = cached(db, settings, name, key)
        if hit is not None:
            return hit, name, True, position > 0
        try:
            found = dedupe(live())
        except src.SourceFailedError as error:
            log.info("%s did not answer: %s", name, error)  # the message holds no query
            continue
        keep(db, settings, name, key, found)
        return found, name, False, position > 0
    raise api_error("sources_unavailable")


def search(
    caller: Caller,
    raw_query: str,
    topic: str | None,
    settings: Settings,
    fetch: Fetch,
    only_open: bool = False,
) -> SearchOut:
    query = clean_query(raw_query)
    db = caller.db
    left = charge_search(db)
    results, answered, was_cached, fell_back = run_search(
        query, db, settings, fetch, Wait(db), only_open
    )
    results = mark_in_topic(results, _held(db, caller.user_id, topic))
    return SearchOut(
        results=[to_out(r, settings) for r in results],
        answered_by=answered,
        fell_back=fell_back,
        cached=was_cached,
        searches_left=left,
    )


def _held(db: UserSupabase, user_id: str, topic: str | None) -> list[Row]:
    if not topic:
        return []
    collection = db.own_collection(user_id, topic)
    return db.held_in_collection(collection) if collection else []


#: What OpenAlex answers when the daily budget is spent (402 or 429): "Similar papers" then hides.
_BUDGET_SPENT = (402, 429)


def _same_title(a: str | None, b: str | None) -> bool:
    """Titles equal once case and punctuation are ignored: OpenAlex often holds one paper as two
    records (a preprint and the published version), and the paper should not be its own match."""

    def plain(text: str | None) -> str:
        return re.sub(r"[^a-z0-9]+", "", (text or "").lower())

    return bool(plain(a)) and plain(a) == plain(b)


def _own_record(paper: Row, settings: Settings, fetch: Fetch, wait: Wait) -> PaperResult | None:
    """OpenAlex's record of one of the student's papers, by its arXiv DOI or its own DOI. None when
    OpenAlex does not know it or its daily budget is spent: the caller then says "not available"
    (and the page hides the button). A source that is down is a different, retryable error."""
    candidates = src.similar_candidates(paper.get("doi"), paper.get("arxiv_id"))
    try:
        for doi in candidates:
            found = src.lookup_openalex_doi(doi, fetch, settings.openalex_key, wait)
            if found is not None:
                return found
    except src.SourceFailedError as error:
        if error.status in _BUDGET_SPENT:
            return None
        raise api_error("sources_unavailable") from None
    return None


def similar(caller: SignedIn, paper_id: str, settings: Settings, fetch: Fetch) -> SearchOut:
    """Papers close in meaning to one of the student's own papers (OpenAlex, by title and
    abstract). The lookup of the paper is free and comes first, so a paper OpenAlex does not know
    costs the student nothing; only the search is charged, like any search."""
    db = caller.db
    paper = db.paper_identity(caller.user_id, paper_id)
    if paper is None:
        raise api_error("paper_not_found")
    wait = Wait(db)
    mine = _own_record(paper, settings, fetch, wait)
    if mine is None or not src.semantic_query(mine):
        raise api_error("similar_unavailable")
    left = charge_search(db)
    try:
        found = src.similar_openalex(mine, fetch, settings.openalex_key, wait)
    except src.SourceFailedError as error:
        if error.status in _BUDGET_SPENT:
            raise api_error("similar_unavailable") from None
        raise api_error("sources_unavailable") from None
    own_ids = {r.source_id for r in mine.routes}
    found = [
        r
        for r in dedupe(found)
        if not _same_title(r.title, mine.title)
        and not any(route.source_id in own_ids for route in r.routes)
    ][: src.RESULTS]
    found = mark_in_topic(found, _all_held(db, caller.user_id))
    return SearchOut(
        results=[to_out(r, settings) for r in found],
        answered_by="openalex",
        fell_back=False,
        cached=False,
        searches_left=left,
    )


def _all_held(db: UserSupabase, user_id: str) -> list[Row]:
    collection = db.own_collection(user_id)
    return db.held_in_collection(collection) if collection else []


# ── adding ──────────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Copy:
    """A copy we may download: where from, its licence, and the record it was found in."""

    url: str
    licence: str
    record: PaperResult
    source: SourceName
    #: The source's own id for the paper (a W-id at OpenAlex, an arXiv id at arXiv).
    source_id: str
    #: Where this copy is hosted: stored with the paper, so which copy was added is on record.
    host: str


def find_copy(
    source: SourceName, source_id: str, settings: Settings, fetch: Fetch, turn: src.Turn
) -> Copy:
    """Look the paper up again at its source and decide which copy, if any, may be kept.

    Two ways to a copy (owner, 2026-12-31). OpenAlex's best open copy, when it is not hosted on
    arXiv and its licence is CC BY, CC BY-SA or CC0: that licence belongs to that file. Otherwise,
    for a paper that is on arXiv, arXiv's own record of the licence decides and the copy is
    arXiv's; there is no fall back to OpenAlex's copy when arXiv says no, because OpenAlex's
    licence for an arXiv copy would be a claim arXiv contradicts.
    """
    try:
        if source == "arxiv":
            record = src.lookup_arxiv(source_id, fetch, turn)
            arxiv_id: str | None = source_id
        elif source == "openalex":
            record = src.lookup_openalex(source_id, fetch, settings.openalex_key, turn)
            arxiv_id = record.arxiv_id if record else None
        else:
            raise api_error("result_unknown")
        if record is None:
            raise api_error("result_unknown")
        route = record.routes[0]
        key = settings.openalex_key
        if (
            source == "openalex"
            and route.licence
            and can_add(route.licence)
            and record.has_pdf
            and key
            and (not arxiv_id or _elsewhere(route))
        ):
            url = src.openalex_pdf_url(source_id, key)
            if url:
                return Copy(
                    url,
                    route.licence,
                    record,
                    "openalex",
                    source_id,
                    route.copy_host or "openalex.org",
                )
        if arxiv_id:
            licence = src.arxiv_licence_of(arxiv_id, fetch, turn)
            url = src.arxiv_pdf_url(arxiv_id)
            if licence and can_add(licence) and url:
                return Copy(url, licence, record, "arxiv", arxiv_id, "arxiv.org")
            raise api_error("cannot_add_licence")
    except src.SourceFailedError:
        raise api_error("sources_unavailable") from None
    raise api_error("cannot_add_licence")


def download(url: str, fetch: Fetch) -> bytes:
    """The PDF at `url`, or an `download_failed` refusal. Every address, the first and each
    redirect, must pass the host list; the file must stay under the limit and must be a PDF."""
    current = url
    for _ in range(MAX_HOPS + 1):
        if check_pdf_url(current):
            raise api_error("download_failed")
        try:
            got = fetch("GET", current, {}, 20.0, MAX_PDF_BYTES)
        except FetchError:
            raise api_error("download_failed") from None
        if got.status in (301, 302, 303, 307, 308):
            if not got.location or check_hop(current, got.location):
                raise api_error("download_failed")
            current = urljoin(current, got.location)
            continue
        if got.status != 200 or not got.body or not looks_like_pdf(got.body[:1024]):
            raise api_error("download_failed")
        return got.body
    raise api_error("download_failed")


def _author_rows(names: tuple[str, ...]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for name in names:
        given, _, family = name.rpartition(" ")
        rows.append({"family": family, "given": given, "full": name})
    return rows


def _file_name(title: str | None) -> str:
    base = re.sub(r"[^\w\- ]+", "", title or "paper").strip()[:80] or "paper"
    return f"{base}.pdf"


def add(
    caller: SignedIn,
    raw_id: str,
    topic: uuid.UUID | None,
    settings: Settings,
    fetch: Fetch,
) -> PaperStatus:
    parsed = parse_result_id(raw_id)
    if parsed is None:
        raise api_error("result_unknown")
    source, source_id = parsed
    db = caller.db
    collection = db.own_collection(caller.user_id, str(topic) if topic else None)
    if collection is None:
        raise api_error("topic_not_found")
    # Room first (count and size); the database repeats these checks where they cannot be raced.
    held = [int(row["file_size_bytes"]) for row in db.own_papers(caller.user_id)]
    problem = check_library(held, 1)
    if problem:
        raise api_error(problem)

    turn = Wait(db)
    copy = find_copy(source, source_id, settings, fetch, turn)
    data = download(copy.url, fetch)
    problem = check_library(held, len(data))
    if problem:
        raise api_error(problem)

    record = copy.record
    route = record.routes[0]
    paper_id = str(uuid.uuid4())
    path = f"{caller.user_id}/{paper_id}.pdf"
    row: Row = {
        "id": paper_id,
        "collection_id": collection,
        "storage_path": path,
        "original_filename": _file_name(record.title),
        "file_size_bytes": len(data),
        "status": "uploading",
        "licence": copy.licence,
        # Which copy was added: its source, the record page for it (rebuilt from the id, never
        # copied from a response) and the host that served it.
        "source": copy.source,
        "source_url": source_link(copy.source, copy.source_id),
        "copy_host": copy.host,
    }
    sources: dict[str, str] = {}
    for column, value in (
        ("title", record.title),
        ("year", record.year),
        ("doi", record.doi),
        ("arxiv_id", record.arxiv_id),
        ("authors", _author_rows(record.authors) or None),
    ):
        if value:
            row[column] = value
            sources[column] = route.source
    if sources:
        row["metadata_sources"] = sources
    inserted = db.insert_paper(row)
    if inserted.status == 409:
        refusal = DATABASE_REFUSALS.get(error_message(inserted))
        if refusal:
            raise api_error(refusal)
    if inserted.status != 201:
        raise SupabaseError(f"the paper was not created: {inserted.status}")
    try:
        db.put_to_signed_url(db.signed_upload_url(path), data)
        return complete(caller, paper_id)
    except BaseException:
        with contextlib.suppress(SupabaseError):
            discard(db, paper_id, path)
        raise


# ── routes ──────────────────────────────────────────────────────────────────────────────────
class LicenceAnswer(BaseModel):
    can_add: bool
    licence: str | None


def check_licence(caller: SignedIn, raw_id: str, settings: Settings, fetch: Fetch) -> LicenceAnswer:
    """arXiv's own record of a paper's licence (cached for a day, signed like a search)."""
    parsed = parse_result_id(raw_id)
    if parsed is None or parsed[0] != "arxiv":
        raise api_error("result_unknown")
    arxiv_id = parsed[1]
    db = caller.db
    key = f"licence:{arxiv_id}"
    hit = cached(db, settings, "arxiv", key)
    if hit and hit[0].routes:
        licence = hit[0].routes[0].licence
        return LicenceAnswer(can_add=can_add(licence), licence=licence)
    try:
        licence = src.arxiv_licence_of(arxiv_id, fetch, Wait(db))
    except src.SourceFailedError:
        raise api_error("sources_unavailable") from None
    keep(db, settings, "arxiv", key, [PaperResult(routes=(Route("arxiv", arxiv_id, licence),))])
    return LicenceAnswer(can_add=can_add(licence), licence=licence)


class AddRequest(BaseModel):
    result_id: str
    topic_id: uuid.UUID | None = None


@router.get("/papers/search")
def papers_search(
    q: str, caller: AnyCaller, topic: uuid.UUID | None = None, only_open: bool = False
) -> SearchOut:
    """Search for papers. Open to demo sessions too (a smaller daily allowance)."""
    try:
        return search(
            caller,
            q,
            str(topic) if topic else None,
            settings_from(os.environ),
            http_fetch,
            only_open,
        )
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error


@router.get("/papers/{paper_id}/similar")
def papers_similar(paper_id: uuid.UUID, caller: CurrentUser) -> SearchOut:
    try:
        return similar(caller, str(paper_id), settings_from(os.environ), http_fetch)
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error


@router.get("/papers/check-licence")
def papers_check_licence(result: str, caller: CurrentUser) -> LicenceAnswer:
    """arXiv's own licence for a paper on arXiv; the add button waits for it."""
    try:
        return check_licence(caller, result, settings_from(os.environ), http_fetch)
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error


@router.post("/papers/add", status_code=201)
def papers_add(request: AddRequest, caller: CurrentUser) -> PaperStatus:
    """Add a found paper to a topic. Demo sessions are refused by CurrentUser (D8)."""
    try:
        return add(
            caller, request.result_id, request.topic_id, settings_from(os.environ), http_fetch
        )
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error

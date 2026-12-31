"""POST /api/v1/questions: ask the papers a question (slice 2.3, ADR 0021).

The steps, in this order, and why the order matters:

 1. validate       a bad question costs nothing: it is refused before anything is charged. That
                   includes the papers named with @ (D37): at most 5, each one ready and in the
                   collection being asked.
 2. (demo only)    a precomputed demo answer for exactly this question is served and nothing is
                   charged, embedded or sent to a model (D24c): at the global ceiling the demo's
                   suggested questions keep working.
 3. one at a time  take this session's question slot (D39). If a question of theirs is still
                   running, refuse with `question_in_flight`, and charge nothing. The slot is
                   given back when the answer is complete or the question fails, and expires by
                   itself after two minutes.
 4. charge         one question through `record_usage` (D22, D24). Refused with `allowance_spent`
                   or `ceiling_reached`, and charged BEFORE any model is called. Never refunded,
                   not even when the model then fails (ADR 0018): a refund a user's own session
                   could call would be a hole in the quota.
 5. embed          the question, with the caller's own token (ADR 0019).
 6. search         `hybrid_search` as the caller, so RLS decides whose chunks exist for them.
                   Named papers narrow it, and with two or more each keeps its own share.
 7. refuse         if the best chunk is not close enough in meaning, say so WITHOUT calling the
                   model: it costs no Groq tokens, understands synonyms, and is testable (D34).
                   With several named papers, one with nothing close enough is left out and
                   listed in `nothing_relevant_in`.
 8. answer         Groq, streamed, from the top N chunks (a setting, default 10).
 9. verify         deterministic checks (R5). A sentence that fails is removed, never shown cited.
10. save           signed-in users only, in their own library (D23); tokens are recorded.

Everything before step 8 happens before the first byte of the response, so every refusal is a
proper HTTP error with a code. From step 8 the answer is streamed as newline-delimited JSON:

    {"type": "start", "remaining": 7}
    {"type": "delta", "text": "Irregular bedtimes went with more errors [2]. "}   (many)
    {"type": "final", "answer": {...}}        # the checked answer: the one to show as cited

The streamed text is a DRAFT: the client shows it without citations and replaces it with `final`.
"""

from __future__ import annotations

import json
import logging
import os
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, cast
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app import embedding, llm, usage
from app.errors import ERRORS, api_error
from app.session import AnyCaller, Caller
from app.supabase import Reply, Row, SupabaseError, UserSupabase, error_code
from litlens_core.answer import (
    ANSWER,
    AnswerSettings,
    Source,
    Verification,
    decide,
    fit_sources,
    render_sources,
    verify,
)
from litlens_core.answer.settings import (
    MAX_MENTIONED_PAPERS,
    MAX_QUESTION_CHARS,
    MENTION_CANDIDATES,
    NEAREST_CANDIDATES,
    places_per_paper,
)
from litlens_core.llm import LLMClient, LLMError, TextStream, Usage

log = logging.getLogger("litlens.questions")

router = APIRouter()

#: The one demo collection (D21): a fixed id, written into the first migration.
DEMO_COLLECTION_ID = "00000000-0000-0000-0000-0000000000de"

Scope = Literal["library", "demo"]
Event = dict[str, Any]

#: Said when nothing in the papers is close enough in meaning. The web app words it itself, by
#: `status`; this is the plain fallback for anyone calling the API directly.
NO_EVIDENCE_MESSAGE = "I can't find this in your papers."
UNVERIFIED_MESSAGE = "I couldn't put together an answer I could check against your papers."


class QuestionRequest(BaseModel):
    question: str
    #: "library": the signed-in student's own papers. "demo": the shared demo collection.
    scope: Scope = "library"
    #: Papers named with @ (D37). Empty: the whole collection, as before.
    paper_ids: list[str] = []
    #: The topic being asked (D40). Without one: the student's first, or the first demo topic.
    topic_id: str | None = None


@dataclass
class Services:
    """What the flow needs from outside, so tests can put fakes in every place."""

    embedder: embedding.Embedder
    client: Callable[[], LLMClient]
    settings: AnswerSettings
    #: The second reader of a card (qwen). None: no second check is possible, and cards are saved
    #: "Not double-checked". It never writes an answer.
    checker: Callable[[], LLMClient] | None = None
    clock: Callable[[], float] = time.monotonic
    #: Called with the name of each step as it begins. Tests use it to check the order.
    step: Callable[[str], None] = lambda _name: None


def services() -> Services:
    """The real ones, built from the environment on each request (cheap: nothing connects yet)."""
    target = _supabase_target()
    return Services(
        embedder=embedding.EdgeEmbedder(target[0], target[1]),
        client=lambda: llm.get_client(os.environ),
        settings=AnswerSettings.from_environ(os.environ),
        checker=lambda: llm.get_checker(os.environ),
    )


def _supabase_target() -> tuple[str, str]:
    from app.keep_alive import load_target

    found = load_target(os.environ)
    if found is None:
        raise api_error("not_configured")
    return found.url, found.anon_key


# ── step 1: validate ────────────────────────────────────────────────────────────────────────
def clean_question(raw: str) -> str:
    """The question with its whitespace tidied; refused if empty or longer than the limit."""
    question = " ".join(raw.split())
    if not question:
        raise api_error("question_empty")
    if len(question) > MAX_QUESTION_CHARS:
        raise api_error("question_too_long")
    return question


def clean_paper_ids(raw: Sequence[str]) -> list[str]:
    """The named papers, each once, in the order given; refused if too many or not ids at all."""
    found: list[str] = []
    for value in raw:
        try:
            paper_id = str(UUID(value))
        except ValueError:
            raise api_error("paper_not_in_library") from None
        if paper_id not in found:
            found.append(paper_id)
    if len(found) > MAX_MENTIONED_PAPERS:
        raise api_error("too_many_papers")
    return found


def clean_topic_id(raw: str | None) -> str | None:
    """The topic asked for, as a UUID; refused if it is not one."""
    if raw is None:
        return None
    try:
        return str(UUID(raw))
    except ValueError:
        raise api_error("topic_not_found") from None


def collection_for(caller: Caller, scope: Scope, topic: str | None = None) -> str | None:
    """The one collection a question searches: a demo topic, or one of the caller's own (D31).

    A topic that is named must be one the scope allows. Someone else's and one that does not
    exist get the same refusal. None: a student who has no topic yet.
    """
    if scope == "demo":
        if topic is None or topic == DEMO_COLLECTION_ID:
            return DEMO_COLLECTION_ID
        found = caller.db.demo_topic(topic)
    else:
        found = caller.db.own_collection(caller.user_id, topic)
    if found is None and topic is not None:
        raise api_error("topic_not_found")
    return found


def mentioned_papers(
    caller: Caller, scope: Scope, paper_ids: list[str], topic: str | None = None
) -> list[Row]:
    """The named papers, as rows, in the order named. Each must be a ready paper in the
    collection being asked.

    Another student's paper and a paper that does not exist get the same answer, so this cannot
    be used to find out which ids are real.
    """
    if not paper_ids:
        return []
    collection = collection_for(caller, scope, topic)
    rows = caller.db.papers_in_collection(collection, paper_ids) if collection else []
    by_id = {str(r["id"]): r for r in rows}
    if any(i not in by_id for i in paper_ids):
        raise api_error("paper_not_in_library")
    if any(by_id[i].get("status") != "ready" for i in paper_ids):
        raise api_error("paper_not_ready")
    return [by_id[i] for i in paper_ids]


# ── steps 3 and 4: one at a time, then charge ───────────────────────────────────────────────
def charge(db: UserSupabase, kind: str = "question") -> int:
    """Charge one question (or other metered kind); returns how many the caller has left today."""
    reply: Reply = db.record_usage(kind)
    if reply.status == 200 and isinstance(reply.body, int) and not isinstance(reply.body, bool):
        return reply.body
    refusal = error_code(reply)
    if reply.status == 429 and refusal in ("allowance_spent", "ceiling_reached"):
        raise api_error(refusal)
    raise SupabaseError(f"the {kind} was not charged: {reply.status}")


@dataclass
class Slot:
    """This session's one question in flight (D39). Freeing it twice does nothing."""

    db: UserSupabase
    token: str | None

    def free(self) -> None:
        if self.token is None:
            return
        token, self.token = self.token, None
        try:
            self.db.end_question(token)
        except SupabaseError as error:
            # It expires by itself; failing the answer over it would be worse.
            log.warning("a question slot was not freed: %s", error)


def take_slot(db: UserSupabase) -> Slot:
    token = db.begin_question()
    if token is None:
        raise api_error("question_in_flight")
    return Slot(db, token)


# ── building the answer payload ─────────────────────────────────────────────────────────────
def _paper(row: Row) -> Row:
    return {
        "id": row["id"],
        "title": row.get("title"),
        "authors": row.get("authors") or [],
        "year": row.get("year"),
        "journal": row.get("journal"),
        "volume": row.get("volume"),
        "issue": row.get("issue"),
        "page_range": row.get("page_range"),
        "doi": row.get("doi"),
        "publisher": row.get("publisher"),
        "arxiv_id": row.get("arxiv_id"),
        "page_count": row.get("page_count"),
        "metadata_sources": row.get("metadata_sources") or {},
    }


def _passage(row: Row) -> Row:
    return {
        "chunk_id": row["id"],
        "paper_id": row["paper_id"],
        "page_start": row["page_start"],
        "page_end": row["page_end"],
        "section": row.get("section"),
        "text": row["text"],
    }


def refusal_payload(
    question: str, status: Literal["no_evidence", "unverified"], remaining: int | None
) -> Row:
    message = NO_EVIDENCE_MESSAGE if status == "no_evidence" else UNVERIFIED_MESSAGE
    return {
        "status": status,
        "message": message,
        "question": question,
        "sentences": [],
        "sources": [],
        "papers": [],
        "removed": 0,
        "not_covered": None,
        "sources_sent": 0,
        "remaining": remaining,
        "model": None,
        "prompt_version": None,
        "usage": None,
        "timing": {},
    }


def answered_payload(
    question: str,
    verification: Verification,
    sources: list[Source],
    chunk_rows: Mapping[str, Row],
    remaining: int | None,
) -> Row:
    """The checked answer: only sentences that passed, only the passages they cite."""
    by_number = {s.number: s for s in sources}
    cited = [by_number[n] for n in verification.cited_numbers]
    papers: dict[str, Row] = {}
    for source in cited:
        embedded = chunk_rows[source.chunk_id].get("papers")
        if isinstance(embedded, dict):
            papers[source.paper_id] = _paper(cast(Row, embedded))
    return {
        "status": "answered",
        "message": None,
        "question": question,
        "sentences": [
            {
                "id": f"s{s.index}",
                "text": s.text,
                "citations": [by_number[n].chunk_id for n in s.citations],
            }
            for s in verification.kept
        ],
        "sources": [_passage(chunk_rows[s.chunk_id]) for s in cited],
        "papers": list(papers.values()),
        "removed": len(verification.removed),
        # What the model said the papers do not cover: its own field, shown apart, never cited.
        "not_covered": verification.not_covered,
        "remaining": remaining,
    }


def _saved_sentences(payload: Row) -> list[Row]:
    return [
        {"id": s["id"], "text": s["text"], "citations": s["citations"]}
        for s in payload["sentences"]
    ]


# ── step 2: a precomputed demo answer ───────────────────────────────────────────────────────
def precomputed(
    db: UserSupabase, question: str, collection: str = DEMO_COLLECTION_ID
) -> Row | None:
    """The topic's stored answer to exactly this question, rebuilt with its passages; else None."""
    found = db.demo_answer(question, collection)
    stored = found.get("answer") if found else None
    if not isinstance(stored, list) or not stored:
        return None
    sentences = cast(list[Row], stored)
    ids = sorted({str(c) for s in sentences for c in cast(list[object], s.get("citations", []))})
    rows = {str(r["id"]): r for r in db.chunks_with_papers(ids)} if ids else {}
    if any(i not in rows for i in ids):
        return None  # a cited passage is gone: better to ask the model than show a broken answer
    papers: dict[str, Row] = {}
    for row in rows.values():
        embedded = row.get("papers")
        if isinstance(embedded, dict):
            papers[str(row["paper_id"])] = _paper(cast(Row, embedded))
    return {
        "status": "answered",
        "message": None,
        "question": question,
        "sentences": [
            {
                "id": str(s.get("id", f"s{i}")),
                "text": str(s["text"]),
                "citations": [str(c) for c in cast(list[object], s.get("citations", []))],
            }
            for i, s in enumerate(sentences, start=1)
        ],
        "sources": [_passage(rows[i]) for i in ids],
        "papers": list(papers.values()),
        "removed": 0,
        "not_covered": None,
        "sources_sent": 0,
        "remaining": None,
        "precomputed": True,
        "model": str(found["model"]) if found else None,
        "prompt_version": str(found["prompt_version"]) if found else None,
        "usage": None,
        "timing": {},
    }


# ── steps 5 to 7: find the evidence ─────────────────────────────────────────────────────────
@dataclass
class Evidence:
    sources: list[Source]
    chunk_rows: dict[str, Row]
    timing: dict[str, float] = field(default_factory=dict[str, float])
    best_similarity: float | None = None
    #: Named papers left out because nothing in them was close enough: {"id", "title"}.
    nothing_relevant_in: list[Row] = field(default_factory=list[Row])


def closest_passages(
    db: UserSupabase, vector: list[float], collection: str, ids: list[str], rrf_k: int
) -> list[Row]:
    """Each named paper's one closest passage in meaning.

    The passages that go to the model are ranked by BOTH searches, so a paper's closest passage
    is often not among its few places, and judging the paper by those would leave out papers
    that do have something relevant (measured: 25 times in 560, ADR 0024). Asking with no
    keyword text ranks by meaning alone, and one place per paper keeps each paper's first.
    """
    return db.hybrid_search("", vector, collection, len(ids), NEAREST_CANDIDATES, rrf_k, ids, 1)


def below_minimum(nearest: list[Row], papers: list[Row], minimum: float) -> list[Row]:
    """The named papers whose closest passage is not close enough in meaning (D37)."""
    best: dict[str, float] = {}
    for hit in nearest:
        similarity = hit.get("meaning_similarity")
        if similarity is not None:
            paper_id = str(hit["paper_id"])
            best[paper_id] = max(float(similarity), best.get(paper_id, 0.0))
    return [
        {"id": str(p["id"]), "title": p.get("title") or p.get("original_filename")}
        for p in papers
        if best.get(str(p["id"]), -1.0) < minimum
    ]


def find_evidence(
    caller: Caller,
    question: str,
    scope: Scope,
    svc: Services,
    papers: list[Row],
    topic: str | None = None,
) -> Evidence | None:
    """Steps 5 to 7. None means "refuse: nothing close enough" (and the model is never called)."""
    db = caller.db
    timing: dict[str, float] = {}

    svc.step("embed")
    started = svc.clock()
    try:
        vector = svc.embedder.embed(caller.token, question)
    except embedding.EmbedError as error:
        raise _embed_refusal(error) from error
    timing["embed_s"] = svc.clock() - started

    collection = collection_for(caller, scope, topic)
    if collection is None:
        return None

    svc.step("search")
    started = svc.clock()
    ids = [str(p["id"]) for p in papers]
    try:
        found = db.hybrid_search(
            question,
            vector,
            collection,
            svc.settings.top_n,
            MENTION_CANDIDATES if len(ids) > 1 else svc.settings.candidates,
            svc.settings.rrf_k,
            ids or None,
            places_per_paper(svc.settings.top_n, len(ids)),
        )
        nearest = (
            closest_passages(db, vector, collection, ids, svc.settings.rrf_k)
            if len(ids) > 1
            else []
        )
    except SupabaseError as error:
        raise api_error("search_unavailable") from error
    timing["search_s"] = svc.clock() - started

    similarities = [
        float(r["meaning_similarity"])
        for r in [*found, *nearest]
        if r.get("meaning_similarity") is not None
    ]
    best = max(similarities, default=None)
    if best is None or best < svc.settings.min_similarity:
        return Evidence([], {}, timing, best)

    left_out: list[Row] = []
    if len(papers) > 1:
        left_out = below_minimum(nearest, papers, svc.settings.min_similarity)
        dropped = {p["id"] for p in left_out}
        found = [r for r in found if str(r["paper_id"]) not in dropped]

    started = svc.clock()
    rows = {str(r["id"]): r for r in db.chunks_with_papers([str(r["chunk_id"]) for r in found])}
    timing["fetch_s"] = svc.clock() - started
    ranked: list[Source] = []
    for number, hit in enumerate(found, start=1):
        row = rows.get(str(hit["chunk_id"]))
        if row is None:
            continue  # deleted between the search and the read
        embedded = row.get("papers")
        title = cast(Row, embedded).get("title") if isinstance(embedded, dict) else None
        ranked.append(
            Source(
                number=number,
                chunk_id=str(row["id"]),
                paper_id=str(row["paper_id"]),
                text=str(row["text"]),
                page_start=int(row["page_start"]),
                page_end=int(row["page_end"]),
                section=cast("str | None", row.get("section")),
                paper_title=str(title) if title else None,
            )
        )
    sources = fit_sources(ranked, svc.settings.max_source_chars)
    if len(sources) < len(ranked):
        log.warning(
            "the source cap dropped %d of %d passages (cap %d characters)",
            len(ranked) - len(sources),
            len(ranked),
            svc.settings.max_source_chars,
        )
    return Evidence(sources, rows, timing, best, left_out)


def _embed_refusal(error: embedding.EmbedError) -> HTTPException:
    if error.kind == "spent":
        return api_error("allowance_spent")
    if error.kind == "refused":
        return api_error("not_signed_in")
    return api_error("search_unavailable")


# ── the flow ────────────────────────────────────────────────────────────────────────────────
def ask(caller: Caller, request: QuestionRequest, svc: Services) -> Iterator[Event]:
    """Steps 1 to 7 now (raising an API error to refuse), then the events of steps 8 to 10.

    Nothing is charged until the question is valid, the scope is allowed, the AI is configured
    and no other question of this session is running. Once charged it is never refunded.
    """
    svc.step("validate")
    question = clean_question(request.question)
    paper_ids = clean_paper_ids(request.paper_ids)
    topic = clean_topic_id(request.topic_id)
    if request.scope == "library" and caller.is_anonymous:
        raise api_error("library_needs_account")

    try:
        # A named topic is checked here, before a prepared answer or a charge.
        collection = collection_for(caller, request.scope, topic) if topic else None
        papers = mentioned_papers(caller, request.scope, paper_ids, topic)

        # A precomputed answer was written from the whole demo, so it is not the answer to the
        # same words asked of particular papers. It costs nothing, so it needs no slot.
        if request.scope == "demo" and not papers:
            ready = precomputed(caller.db, question, collection or DEMO_COLLECTION_ID)
            if ready is not None:
                svc.step("precomputed")
                return iter(
                    [{"type": "start", "remaining": None}, {"type": "final", "answer": ready}]
                )

        try:
            client = svc.client()
        except HTTPException as error:  # no key: refused before anything is charged
            raise api_error("ai_not_configured") from error

        svc.step("slot")
        slot = take_slot(caller.db)
    except SupabaseError as error:
        log.warning("a question's database step failed: %s", error)
        raise api_error("supabase_unavailable") from error

    try:
        return _answer(caller, request.scope, question, papers, client, slot, svc, topic)
    except SupabaseError as error:
        slot.free()
        log.warning("a question's database step failed: %s", error)
        raise api_error("supabase_unavailable") from error
    except BaseException:
        slot.free()
        raise


def _answer(
    caller: Caller,
    scope: Scope,
    question: str,
    papers: list[Row],
    client: LLMClient,
    slot: Slot,
    svc: Services,
    topic: str | None = None,
) -> Iterator[Event]:
    """Steps 4 to 7, then the stream. The stream frees the slot; so does an early end here."""
    svc.step("charge")
    remaining = charge(caller.db)
    start: Event = {"type": "start", "remaining": remaining}

    evidence = find_evidence(caller, question, scope, svc, papers, topic)
    if evidence is None or not evidence.sources:
        log.info(
            "no evidence: best similarity %s",
            None if evidence is None else evidence.best_similarity,
        )
        payload = refusal_payload(question, "no_evidence", remaining)
        if evidence is not None:
            payload["timing"] = evidence.timing
        slot.free()
        return iter([start, {"type": "final", "answer": payload}])

    svc.step("model")
    stream = client.stream(
        ANSWER,
        max_tokens=svc.settings.max_output_tokens,
        sources=render_sources(evidence.sources),
        question=question,
    )
    pieces = iter(stream)
    try:
        first = next(pieces, None)  # a limit or an outage shows up here, before any byte is sent
    except LLMError as error:
        raise llm.refusal_for(error) from error
    events = _stream(
        caller, scope, question, start, evidence, stream, first, pieces, slot, svc, topic
    )
    return _freeing(events, slot)


def _freeing(events: Iterator[Event], slot: Slot) -> Iterator[Event]:
    """The events, with the slot freed however they end, including a reader who hangs up."""
    try:
        yield from events
    finally:
        slot.free()


def _stream(
    caller: Caller,
    scope: Scope,
    question: str,
    start: Event,
    evidence: Evidence,
    stream: TextStream,
    first: str | None,
    pieces: Iterator[str],
    slot: Slot,
    svc: Services,
    topic: str | None = None,
) -> Iterator[Event]:
    began = svc.clock()
    remaining = start["remaining"]
    yield start
    try:
        if first is not None:
            yield {"type": "delta", "text": first}
        for text in pieces:
            yield {"type": "delta", "text": text}
    except LLMError as error:
        # Nothing already shown can be taken back, so a broken stream is an error, not a cut-off.
        refusal = llm.refusal_for(error)
        log.warning("stream broke after it started: %s", type(error).__name__)
        slot.free()
        yield {"type": "error", **cast(Mapping[str, Any], refusal.detail)}
        return

    result = stream.result
    text: str = result.output if result else ""
    model = result.model if result else None
    used: Usage = result.usage if result else Usage()

    svc.step("verify")
    by_number = {s.number: s.text for s in evidence.sources}
    verification = verify(text, by_number)
    outcome = decide(verification)
    if outcome == "answered":
        payload = answered_payload(
            question, verification, evidence.sources, evidence.chunk_rows, remaining
        )
        payload["model"] = model
        payload["prompt_version"] = ANSWER.stamp
    elif outcome == "not_covered":
        # The model looked and said the papers do not say. That is an answer, not a failure, and
        # it is shown as the "not found" refusal with the model's own words about what is missing.
        payload = refusal_payload(question, "no_evidence", remaining)
        payload["not_covered"] = verification.not_covered
    else:
        payload = refusal_payload(question, "unverified", remaining)
        payload["removed"] = len(verification.removed)
    payload["sources_sent"] = len(evidence.sources)
    payload["nothing_relevant_in"] = evidence.nothing_relevant_in
    payload["usage"] = {"input_tokens": used.input_tokens, "output_tokens": used.output_tokens}
    payload["timing"] = {
        **evidence.timing,
        "first_token_s": stream.first_token_s,
        "total_s": svc.clock() - began,
    }
    log.info(
        "answer: %s, %d of %d sentences kept, %d sources sent, %d cited, tokens %d in %d out",
        outcome,
        len(verification.kept),
        len(verification.sentences),
        len(evidence.sources),
        len(verification.cited_numbers),
        used.input_tokens,
        used.output_tokens,
    )

    # The model is finished, so the next question may start: freed BEFORE the answer goes out,
    # or a quick follow-up would be told this one is still running.
    slot.free()
    # The checked answer goes out first. Saving it and tallying tokens take a few round trips to
    # the database, and the reader should not wait for them. The reader must keep reading until
    # the stream ends: a client that hangs up after "final" would cancel what follows.
    yield {"type": "final", "answer": payload}
    svc.step("save")
    _save(caller, scope, question, payload, outcome == "answered", topic)
    usage.record_tokens(caller.db, used)


def _save(
    caller: Caller,
    scope: Scope,
    question: str,
    payload: Row,
    answered: bool,
    topic: str | None = None,
) -> bool:
    """Store the question and the checked answer in the student's own library (D23).

    Only for signed-in students asking their own library, and only answers that passed: an
    anonymous visitor's question count is their only database write, and a refusal has no model
    or prompt version to record. A failure here is logged and never raised.
    """
    if caller.is_anonymous or scope != "library" or not answered:
        return False
    try:
        collection = caller.db.own_collection(caller.user_id, topic)
        if collection is None:
            return False
        # Two inserts, question first, so the history reads in order even though both rows
        # would otherwise share one transaction timestamp.
        caller.db.save_messages(
            [{"collection_id": collection, "role": "user", "content": question}]
        )
        caller.db.save_messages(
            [
                {
                    "collection_id": collection,
                    "role": "assistant",
                    "content": " ".join(s["text"] for s in payload["sentences"]),
                    "answer": _saved_sentences(payload),
                    "model": payload["model"],
                    "prompt_version": payload["prompt_version"],
                }
            ]
        )
    except SupabaseError:
        log.warning("the answer was not saved: Supabase did not take it")
        return False
    return True


# ── the endpoint ────────────────────────────────────────────────────────────────────────────
def lines(events: Iterator[Event]) -> Iterator[str]:
    for event in events:
        yield json.dumps(event, separators=(",", ":"), ensure_ascii=False) + "\n"


@router.post("/questions", response_model=None)
def ask_question(request: QuestionRequest, caller: AnyCaller) -> StreamingResponse:
    """Ask the papers a question. See the module docstring for the steps and the stream."""
    events = ask(caller, request, services())
    return StreamingResponse(
        lines(events),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


__all__ = ["ERRORS", "ask", "router"]

"""Research gaps (slice 3.3, R6a and R6b): what the authors state, and what LitLens suggests.

Two requests, both made only on request, both charged as `gaps` (12 a day, no refunds, the
one-in-flight slot, none for demo sessions):

POST /api/v1/papers/{id}/gaps  (part 1, R6a) The gaps the AUTHORS of one paper state themselves.
    validate, slot, charge, read (passages under Limitations, Future Work, Discussion and
    Conclusion headings, then the fixed limitation and future-work search phrases), one call
    (stated-gaps@1), check (each quote exact and in the passage it names, a real gap and not a
    result, a plain label of at most ten words, no "nobody has studied" wording), save. The page
    shows the authors' own words; the label is the only other AI wording. Finding nothing is a
    result and is saved: "No stated gaps in the passages LitLens read."

POST /api/v1/topics/{id}/gap-ideas  (part 2, R6b) Ideas LitLens suggests from those quotes.
    Needs the stated gaps of at least 3 papers of the topic. The model sees ONLY the checked
    quotes from part 1, with their papers. Code checks each idea: it cites quotes that were sent,
    from at least two different papers (counted by code), says nothing about what nobody has
    studied, and carries no quotation marks or numbers of its own. Ideas that fail are dropped.
    The saved row records which papers the topic held, so that a later change can be pointed out.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast

from fastapi import APIRouter

from app import llm, usage
from app.errors import api_error
from app.questions import (
    Services,
    _paper,  # pyright: ignore[reportPrivateUsage]
    _passage,  # pyright: ignore[reportPrivateUsage]
    charge,
    clean_paper_ids,
    clean_topic_id,
    services,
    take_slot,
)
from app.session import AnyCaller, Caller
from app.supabase import Row, SupabaseError
from litlens_core.answer import Source, fit_sources, render_sources
from litlens_core.cards.vectors import VECTORS
from litlens_core.gaps import (
    IDEAS,
    MIN_PAPERS_FOR_IDEAS,
    PHRASES,
    STATED_GAPS,
    IdeasReply,
    QuoteRef,
    StatedGapsReply,
    check_ideas,
    check_stated_gaps,
    gap_chunk_ids,
)
from litlens_core.llm import LLMError, Usage
from litlens_core.references import looks_like_references

log = logging.getLogger("litlens.gaps")
router = APIRouter()

#: The most passage text sent for one paper's stated gaps, in characters (about 3K tokens).
GAP_SOURCE_CHARS = 12_000
#: Hits taken for each fixed phrase; the headings come first.
HITS_PER_PHRASE = 4
#: The most quote text sent for one topic's ideas, in characters (about 3K tokens).
IDEAS_QUOTE_CHARS = 12_000
STATED_MAX_OUTPUT_TOKENS = 1_200
IDEAS_MAX_OUTPUT_TOKENS = 1_500

NONE_FOUND = "No stated gaps in the passages LitLens read."
NO_IDEAS = "LitLens could not make an idea from these quotes that passed its checks."


# ── part 1: stated gaps ─────────────────────────────────────────────────────────────────────
def gather(user: Caller, paper: Row, svc: Services) -> list[Source]:
    """The passages to read: under gap headings first (reading order), then the fixed phrases'
    best hits, once each; never a bibliography passage. Cut to the source cap."""
    paper_id = str(paper["id"])
    collection = str(paper["collection_id"])
    outline = [
        (str(r["id"]), int(r["ordinal"]), cast("str | None", r.get("section")))
        for r in user.db.paper_outline(paper_id)
    ]
    wanted: list[str] = gap_chunk_ids(outline)
    for phrase in PHRASES:
        hits = user.db.hybrid_search(
            phrase,
            VECTORS["limitations"],
            collection,
            HITS_PER_PHRASE,
            svc.settings.candidates,
            svc.settings.rrf_k,
            [paper_id],
            None,
        )
        wanted.extend(str(h["chunk_id"]) for h in hits)
    wanted = list(dict.fromkeys(wanted))
    if not wanted:
        return []
    rows = {str(r["id"]): r for r in user.db.chunks_with_papers(wanted)}
    sources = [
        Source(
            number=number,
            chunk_id=chunk_id,
            paper_id=paper_id,
            text=str(rows[chunk_id]["text"]),
            page_start=int(rows[chunk_id]["page_start"]),
            page_end=int(rows[chunk_id]["page_end"]),
            section=cast("str | None", rows[chunk_id].get("section")),
            paper_title=str(paper.get("title") or "") or None,
        )
        for number, chunk_id in enumerate(
            (c for c in wanted if c in rows and not looks_like_references(str(rows[c]["text"]))),
            start=1,
        )
    ]
    return fit_sources(sources, GAP_SOURCE_CHARS)


def find_stated(user: Caller, raw_id: str, svc: Services) -> Row:
    """Part 1. Raises an API error to refuse; returns the reply for the browser."""
    svc.step("validate")
    (paper_id,) = clean_paper_ids([raw_id])
    try:
        paper = user.db.card_paper(user.user_id, paper_id)
        if paper is None:
            raise api_error("paper_not_found")
        if paper.get("status") != "ready":
            raise api_error("paper_not_ready")
        try:
            client = svc.client()
        except Exception as error:  # no key: refused before anything is charged
            raise api_error("ai_not_configured") from error
        svc.step("slot")
        slot = take_slot(user.db)
    except SupabaseError as error:
        log.warning("a gaps step failed: %s", error)
        raise api_error("supabase_unavailable") from error

    try:
        svc.step("charge")
        try:
            remaining = charge(user.db, "gaps")
            svc.step("read")
            sources = gather(user, paper, svc)
        except SupabaseError as error:
            log.warning("a gaps step failed: %s", error)
            raise api_error("supabase_unavailable") from error
        if not sources:
            return stated_reply(paper_id, [], [], {}, 0, remaining, None, None)
        svc.step("model")
        try:
            done = client.structured(
                STATED_GAPS,
                StatedGapsReply,
                max_tokens=STATED_MAX_OUTPUT_TOKENS,
                title=str(paper.get("title") or "Untitled paper"),
                sources=render_sources(sources),
            )
        except LLMError as error:
            raise llm.refusal_for(error) from error
        svc.step("verify")
        by_number = {s.number: s for s in sources}
        checked = check_stated_gaps(done.output.gaps, {n: s.text for n, s in by_number.items()})
    finally:
        slot.free()

    usage.record_tokens(user.db, done.usage)
    log.info(
        "stated gaps: %d kept, %d removed, %d passages sent, tokens %d in %d out",
        len(checked.kept),
        len(checked.removed),
        len(sources),
        done.usage.input_tokens,
        done.usage.output_tokens,
    )
    items: list[Row] = [
        {
            "quote": g.quote,
            "label": g.label,
            "chunk": by_number[g.source].chunk_id,
            "page_start": by_number[g.source].page_start,
        }
        for g in checked.kept
    ]
    svc.step("save")
    try:
        user.db.save_stated_gaps(
            {
                "paper_id": paper_id,
                "items": items,
                "model": done.model,
                "prompt_version": STATED_GAPS.stamp,
                "created_at": datetime.now(UTC).isoformat(),
            }
        )
    except SupabaseError as error:
        log.warning("stated gaps were not saved: %s", error)
        raise api_error("supabase_unavailable") from error
    chunk_ids = sorted({str(i["chunk"]) for i in items})
    rows = {str(r["id"]): r for r in (user.db.chunks_with_papers(chunk_ids) if chunk_ids else [])}
    return stated_reply(
        paper_id,
        items,
        list(checked.removed),
        rows,
        len(sources),
        remaining,
        done.model,
        done.usage,
    )


def stated_reply(
    paper_id: str,
    items: list[Row],
    removed: Sequence[str],
    rows: dict[str, Row],
    sent: int,
    remaining: int,
    model: str | None,
    used: Usage | None,
) -> Row:
    papers: dict[str, Row] = {}
    for row in rows.values():
        embedded = row.get("papers")
        if isinstance(embedded, dict):
            papers[str(row["paper_id"])] = _paper(cast(Row, embedded))
    return {
        "status": "found" if items else "none",
        "message": None if items else NONE_FOUND,
        "paper_id": paper_id,
        "items": items,
        "sources": [_passage(r) for r in rows.values()],
        "papers": list(papers.values()),
        "removed": len(removed),
        "sources_sent": sent,
        "remaining": remaining,
        "model": model,
        "prompt_version": STATED_GAPS.stamp,
        "usage": (
            {"input_tokens": used.input_tokens, "output_tokens": used.output_tokens}
            if used is not None
            else None
        ),
    }


# ── part 2: ideas ───────────────────────────────────────────────────────────────────────────
def pick_quotes(rows: Sequence[Row]) -> list[tuple[str, str, Row]]:
    """(paper id, title, item) for the quotes to send, one paper after another in turn so that no
    paper crowds the rest out, until the quote text reaches the cap."""
    queues = [
        (str(r["paper_id"]), str(cast(Row, r["papers"]).get("title") or "Untitled paper"),
         list(cast("list[Row]", r["items"])))
        for r in rows
    ]  # fmt: skip
    chosen: list[tuple[str, str, Row]] = []
    used = 0
    position = 0
    while any(len(q[2]) > position for q in queues):
        for paper_id, title, items in queues:
            if len(items) > position:
                size = len(str(items[position]["quote"]))
                if used + size > IDEAS_QUOTE_CHARS:
                    return chosen
                used += size
                chosen.append((paper_id, title, items[position]))
        position += 1
    return chosen


def render_quotes(chosen: Sequence[tuple[str, str, Row]]) -> str:
    return "\n".join(
        f'[{n}] ({title}) "{item["quote"]}"' for n, (_p, title, item) in enumerate(chosen, start=1)
    )


def make_ideas(user: Caller, raw_topic: str, svc: Services) -> Row:
    """Part 2. Raises an API error to refuse; returns the reply for the browser."""
    svc.step("validate")
    topic_id = clean_topic_id(raw_topic)
    try:
        collection = user.db.own_collection(user.user_id, topic_id)
        if collection is None:
            raise api_error("topic_not_found")
        rows = [r for r in user.db.stated_gaps_in(collection) if r.get("items")]
        if len(rows) < MIN_PAPERS_FOR_IDEAS:
            raise api_error("not_enough_gaps")
        try:
            client = svc.client()
        except Exception as error:  # no key: refused before anything is charged
            raise api_error("ai_not_configured") from error
        svc.step("slot")
        slot = take_slot(user.db)
    except SupabaseError as error:
        log.warning("an ideas step failed: %s", error)
        raise api_error("supabase_unavailable") from error

    try:
        svc.step("charge")
        try:
            remaining = charge(user.db, "gaps")
            snapshot = user.db.ready_paper_ids(collection)
        except SupabaseError as error:
            log.warning("an ideas step failed: %s", error)
            raise api_error("supabase_unavailable") from error
        chosen = pick_quotes(rows)
        svc.step("model")
        try:
            done = client.structured(
                IDEAS,
                IdeasReply,
                max_tokens=IDEAS_MAX_OUTPUT_TOKENS,
                topic=user.db.topic_text(collection) or "(the student has not written one)",
                quotes=render_quotes(chosen),
            )
        except LLMError as error:
            raise llm.refusal_for(error) from error
        svc.step("verify")
        quotes = {
            n: QuoteRef(paper_id, str(item["quote"]))
            for n, (paper_id, _t, item) in enumerate(chosen, start=1)
        }
        checked = check_ideas(done.output.ideas, quotes)
    finally:
        slot.free()

    usage.record_tokens(user.db, done.usage)
    log.info(
        "ideas: %d kept, %d removed, %d quotes sent, tokens %d in %d out",
        len(checked.kept),
        len(checked.removed),
        len(chosen),
        done.usage.input_tokens,
        done.usage.output_tokens,
    )
    ideas: list[Row] = [
        {
            "idea": k.idea,
            "why": k.why,
            "quotes": [
                {
                    "paper_id": chosen[n - 1][0],
                    "quote": str(chosen[n - 1][2]["quote"]),
                    "chunk": chosen[n - 1][2]["chunk"],
                }
                for n in k.quotes
            ],
        }
        for k in checked.kept
    ]
    if ideas:
        svc.step("save")
        try:
            user.db.save_ideas(
                {
                    "collection_id": collection,
                    "ideas": ideas,
                    "paper_ids": snapshot,
                    "model": done.model,
                    "prompt_version": IDEAS.stamp,
                    "created_at": datetime.now(UTC).isoformat(),
                }
            )
        except SupabaseError as error:
            log.warning("ideas were not saved: %s", error)
            raise api_error("supabase_unavailable") from error
    return {
        "status": "made" if ideas else "none",
        "message": None if ideas else NO_IDEAS,
        "ideas": ideas,
        "paper_ids": snapshot,
        "removed": len(checked.removed),
        "quotes_sent": len(chosen),
        "remaining": remaining,
        "model": done.model,
        "prompt_version": IDEAS.stamp,
        "usage": {
            "input_tokens": done.usage.input_tokens,
            "output_tokens": done.usage.output_tokens,
        },
    }


def _signed_in(caller: Caller) -> Caller:
    if caller.is_anonymous:
        raise api_error("anonymous_not_allowed")
    return caller


@router.post("/papers/{paper_id}/gaps", response_model=None)
def stated_endpoint(paper_id: str, caller: AnyCaller) -> Row:
    """Find (or find again) the gaps this paper's authors state. See the module docstring."""
    return find_stated(_signed_in(caller), paper_id, services())


@router.post("/topics/{topic_id}/gap-ideas", response_model=None)
def ideas_endpoint(topic_id: str, caller: AnyCaller) -> Row:
    """Suggest ideas from this topic's stated gaps. See the module docstring."""
    return make_ideas(_signed_in(caller), topic_id, services())

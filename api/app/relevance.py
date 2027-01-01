"""POST /api/v1/topics/{id}/relevance: how well up to 4 papers fit the student's topic (slice 3.2).

The student writes what they are researching for a topic (`collections.research_topic`); LitLens
then says, paper by paper, Relevant, Partly or Not relevant, with one or two sentences of reason
and the passages it rests on. It runs only when asked. The steps, in this order, and why:

 1. validate     the topic is the student's own and has a topic text; the papers (1 to 4) are in
                 that topic and ready. A demo session never gets here (signed-out, no allowance).
 2. one at a time  the same one-in-flight slot as a question or a card (D39).
 3. charge       one `relevance` through `record_usage` BEFORE the model is called, never refunded
                 (ADR 0018). One call judges up to 4 papers and costs one.
 4. read         the topic text is embedded once (the caller's own token, like a question). For
                 each paper: its lead passage (abstract, else the first prose passage) and the 3
                 best passages for the topic, found by `hybrid_search` limited to that paper. A
                 passage that is mostly bibliography is never sent. The paper's CARD is never
                 used: it is AI-written, and only the paper's own passages count as evidence.
 5. judge        one structured call (prompt relevance@1) with the papers in separate blocks.
 6. check        per paper (`check_relevance`): one verdict, every cited passage belongs to THAT
                 paper, quotes and numbers match, and a "not relevant" reason claims nothing
                 about the whole paper. A paper that fails stays "not checked" and any earlier
                 verdict for it is left as it was.
 7. save         with the student's own token, replacing each paper's verdict, with the topic text
                 it was checked against (so a changed topic shows the verdict is old).
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import cast

from fastapi import APIRouter
from pydantic import BaseModel

from app import embedding, llm, usage
from app.errors import api_error
from app.questions import (
    Services,
    _embed_refusal,  # pyright: ignore[reportPrivateUsage]
    _paper,  # pyright: ignore[reportPrivateUsage]
    _passage,  # pyright: ignore[reportPrivateUsage]
    charge,
    clean_paper_ids,
    clean_topic_id,
    services,
    take_slot,
)
from app.session import AnyCaller, Caller
from app.supabase import Row, SupabaseError, UserSupabase
from litlens_core.answer import Source, render_sources
from litlens_core.cards import LeadCandidate, lead_chunk_id
from litlens_core.llm import LLMError, Usage
from litlens_core.references import looks_like_references
from litlens_core.relevance import (
    MAX_PAPERS,
    RELEVANCE,
    STORED,
    CheckedPaper,
    PaperPassages,
    RelevanceReply,
    check_relevance,
)

log = logging.getLogger("litlens.relevance")
router = APIRouter()

#: The best passages taken for the topic, besides the lead.
PASSAGES_PER_PAPER = 3
#: Hits asked for, so that bibliography can be skipped and three still found.
CANDIDATES = 8
LEAD_WINDOW = 12
#: The most passage text sent for one paper, in characters; four papers stay near 4K tokens.
PAPER_SOURCE_CHARS = 3_600
#: Four short verdicts with thinking, inside Groq's 8K tokens a minute.
RELEVANCE_MAX_OUTPUT_TOKENS = 1_500


class RelevanceRequest(BaseModel):
    paper_ids: list[str]


def _clean_ids(raw: Sequence[str]) -> list[str]:
    ids = clean_paper_ids(raw)
    if not ids:
        raise api_error("paper_not_in_library")
    if len(ids) > MAX_PAPERS:
        raise api_error("too_many_papers")
    return ids


def gather_one(
    db: UserSupabase, paper: Row, topic: str, vector: list[float], svc: Services, first: int
) -> list[Source]:
    """One paper's passages, numbered from `first`: the lead, then the best for the topic."""
    paper_id = str(paper["id"])
    collection = str(paper["collection_id"])
    lead = lead_chunk_id(
        LeadCandidate(
            str(r["id"]),
            int(r["ordinal"]),
            cast("str | None", r.get("section")),
            str(r["text"]),
        )
        for r in db.paper_start(paper_id, LEAD_WINDOW)
        if not looks_like_references(str(r["text"]))
    )
    hits = db.hybrid_search(
        topic, vector, collection, CANDIDATES, svc.settings.candidates, svc.settings.rrf_k,
        [paper_id], None,
    )  # fmt: skip
    wanted = [str(h["chunk_id"]) for h in hits]
    if lead is not None:
        wanted.append(lead)
    if not wanted:
        return []
    # Only this paper's own passages, whatever the search returned: a passage of another paper
    # must never be shown to the model as evidence for this one.
    rows = {
        str(r["id"]): r
        for r in db.chunks_with_papers(sorted(set(wanted)))
        if str(r["paper_id"]) == paper_id
    }
    best = [
        c
        for c in wanted[: len(hits)]
        if c in rows and c != lead and not looks_like_references(str(rows[c]["text"]))
    ][:PASSAGES_PER_PAPER]
    chosen = ([lead] if lead is not None and lead in rows else []) + best
    sources: list[Source] = []
    used = 0
    for chunk_id in chosen:
        row = rows[chunk_id]
        size = len(str(row["text"]))
        if sources and used + size > PAPER_SOURCE_CHARS:
            break
        used += size
        sources.append(
            Source(
                number=first + len(sources),
                chunk_id=chunk_id,
                paper_id=paper_id,
                text=str(row["text"]),
                page_start=int(row["page_start"]),
                page_end=int(row["page_end"]),
                section=cast("str | None", row.get("section")),
                paper_title=str(paper.get("title") or "") or None,
            )
        )
    return sources


def render_papers(blocks: Sequence[tuple[int, str, list[Source]]]) -> str:
    """The papers in separate blocks: "Paper 1: title" and its own numbered passages."""
    return "\n\n".join(
        f"=== Paper {number}: {title} ===\n\n{render_sources(sources)}"
        for number, title, sources in blocks
    )


def judge(user: Caller, raw_topic: str, request: RelevanceRequest, svc: Services) -> Row:
    """Steps 1 to 7. Raises an API error to refuse; returns the reply for the browser."""
    svc.step("validate")
    topic_id = clean_topic_id(raw_topic)
    ids = _clean_ids(request.paper_ids)
    try:
        collection = user.db.own_collection(user.user_id, topic_id)
        if collection is None:
            raise api_error("topic_not_found")
        topic = user.db.topic_text(collection)
        if topic is None:
            raise api_error("topic_text_empty")
        found = {str(p["id"]): p for p in user.db.papers_in_collection(collection, ids)}
        if len(found) != len(ids):
            raise api_error("paper_not_in_library")
        if any(p.get("status") != "ready" for p in found.values()):
            raise api_error("paper_not_ready")
        try:
            client = svc.client()
        except Exception as error:  # no key: refused before anything is charged
            raise api_error("ai_not_configured") from error
        svc.step("slot")
        slot = take_slot(user.db)
    except SupabaseError as error:
        log.warning("a relevance check's database step failed: %s", error)
        raise api_error("supabase_unavailable") from error

    try:
        svc.step("charge")
        try:
            remaining = charge(user.db, "relevance")
            svc.step("embed")
            try:
                vector = svc.embedder.embed(user.token, topic)
            except embedding.EmbedError as error:
                raise _embed_refusal(error) from error
            svc.step("read")
            papers = [found[i] for i in ids]
            blocks: list[tuple[int, str, list[Source]]] = []
            number = 1
            for position, paper in enumerate(papers, start=1):
                sources = gather_one(user.db, paper, topic, vector, svc, number)
                number += len(sources)
                blocks.append((position, str(paper.get("title") or "Untitled paper"), sources))
        except SupabaseError as error:
            log.warning("a relevance check's database step failed: %s", error)
            raise api_error("supabase_unavailable") from error

        with_passages = [b for b in blocks if b[2]]
        if not with_passages:
            return reply_for(ids, [], {}, [], remaining, None, None)
        svc.step("model")
        try:
            done = client.structured(
                RELEVANCE,
                RelevanceReply,
                max_tokens=RELEVANCE_MAX_OUTPUT_TOKENS,
                topic=topic,
                papers=render_papers(with_passages),
            )
        except LLMError as error:
            raise llm.refusal_for(error) from error
        svc.step("verify")
        checked = check_relevance(
            done.output,
            [PaperPassages(n, {s.number: s.text for s in src}) for n, _t, src in with_passages],
        )
    finally:
        slot.free()

    usage.record_tokens(user.db, done.usage)
    by_block = {n: src for n, _t, src in with_passages}
    kept = [c for c in checked if c.verdict is not None]
    log.info(
        "relevance: %d papers sent, %d verdicts kept, tokens %d in %d out",
        len(with_passages),
        len(kept),
        done.usage.input_tokens,
        done.usage.output_tokens,
    )
    now = datetime.now(UTC).isoformat()
    rows: list[Row] = []
    for item in kept:
        verdict = item.verdict
        assert verdict is not None
        sources = {s.number: s for s in by_block[item.number]}
        rows.append(
            {
                "paper_id": str(papers[item.number - 1]["id"]),
                "topic": topic,
                "verdict": STORED[verdict.label],
                "reason": verdict.reason,
                "citations": [sources[n].chunk_id for n in verdict.sources],
                "model": done.model,
                "prompt_version": RELEVANCE.stamp,
                "created_at": now,
            }
        )
    svc.step("save")
    try:
        if rows:
            user.db.save_relevance(rows)
    except SupabaseError as error:
        log.warning("relevance verdicts were not saved: %s", error)
        raise api_error("supabase_unavailable") from error

    chunk_ids = sorted({c for r in rows for c in cast("list[str]", r["citations"])})
    chunk_rows = {
        str(r["id"]): r for r in (user.db.chunks_with_papers(chunk_ids) if chunk_ids else [])
    }
    return reply_for(ids, rows, chunk_rows, checked, remaining, done.model, done.usage)


def reply_for(
    ids: list[str],
    rows: list[Row],
    chunk_rows: dict[str, Row],
    checked: list[CheckedPaper],
    remaining: int,
    model: str | None,
    used: Usage | None,
) -> Row:
    saved = {str(r["paper_id"]): r for r in rows}
    problems = {c.number: c.problem for c in checked}
    results: list[Row] = []
    for position, paper_id in enumerate(ids, start=1):
        row = saved.get(paper_id)
        if row is None:
            results.append(
                {
                    "paper_id": paper_id,
                    "status": "not_checked",
                    "problem": problems.get(position) or "no_passages",
                }
            )
            continue
        results.append(
            {
                "paper_id": paper_id,
                "status": "checked",
                "verdict": row["verdict"],
                "reason": row["reason"],
                "citations": row["citations"],
                "topic": row["topic"],
            }
        )
    papers: dict[str, Row] = {}
    for chunk in chunk_rows.values():
        embedded = chunk.get("papers")
        if isinstance(embedded, dict):
            papers[str(chunk["paper_id"])] = _paper(cast(Row, embedded))
    return {
        "results": results,
        "sources": [_passage(r) for r in chunk_rows.values()],
        "papers": list(papers.values()),
        "remaining": remaining,
        "model": model,
        "prompt_version": RELEVANCE.stamp,
        "usage": (
            {"input_tokens": used.input_tokens, "output_tokens": used.output_tokens}
            if used is not None
            else None
        ),
    }


@router.post("/topics/{topic_id}/relevance", response_model=None)
def relevance_endpoint(topic_id: str, request: RelevanceRequest, caller: AnyCaller) -> Row:
    """Judge up to 4 papers of this topic against its topic text. See the module docstring.

    Open to any verified session so that the topic text can be embedded with the caller's own
    token; a demo session is refused here, before anything is counted."""
    if caller.is_anonymous:
        raise api_error("anonymous_not_allowed")
    return judge(caller, topic_id, request, services())

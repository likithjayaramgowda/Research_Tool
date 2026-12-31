"""POST /api/v1/papers/{id}/card: make a paper card on request (slice 3.1, D43).

A card is five short fields about one paper (question, method, data, findings, limitations), each
sentence cited to a passage of that paper. It is never made automatically. The steps, in this
order, and why:

 1. validate     the paper is in the student's own library and ready. A demo session never gets
                 here: it is refused as signed-out (it has no allowance either).
 2. one at a time  the card takes the same one-in-flight slot as a question (D39).
 3. charge       one `paper_card` through `record_usage`, BEFORE the model is called and never
                 refunded (ADR 0018). Remaking a card costs another.
 4. read         the paper's lead passage (its abstract, else its first prose passage), and the
                 best three passages for each field from `hybrid_search` limited to this paper
                 (all but the limitations prefer passages outside appendices, by heading; the
                 limitations also get the passages under a heading that names limitations; a
                 passage that is mostly bibliography entries is never sent). The five search
                 phrases are fixed and their vectors are constants, so no embedding call is made.
                 Duplicates go; the text is cut to the source cap in rank order.
 5. write        one structured call (prompt card@3), validated against a schema.
 6. check        the answer's checks plus one: every number must be in a passage the sentence
                 cites. A sentence that fails is removed; a field with none left is empty. If
                 the model had written something for it the field is "left out" (LitLens could
                 not confirm it), which the page words differently from a field the model
                 left empty.
 7. second look  one call to a different model (qwen) that reads each surviving sentence against
                 only the passages it cites. It is a WARNING, never a removal: a sentence it
                 doubts stays, with a one-line "Check this one" note (ADR 0029, addendum: as a
                 remover it failed the owner's rule). Same charge, same in-flight slot, no second
                 allowance. If it cannot run (busy, out of quota, no answer, too much text) the
                 card is still saved, marked "none": the page says "Not double-checked".
 8. save         with the student's own token, replacing the old card only now. If every field is
                 empty, nothing is saved and the reply says so (the card was still charged).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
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
    services,
    take_slot,
)
from app.session import CurrentUser, SignedIn
from app.supabase import Row, SupabaseError, UserSupabase
from litlens_core.answer import Source, fit_sources, render_sources
from litlens_core.cards import (
    CARD,
    FIELDS,
    SUPPORT,
    CardFields,
    CheckedCard,
    LeadCandidate,
    SupportReply,
    appendix_chunk_ids,
    check_card,
    doubts,
    items_of,
    lead_chunk_id,
    limitation_chunk_ids,
    outside_appendices,
    render_items,
    too_big,
)
from litlens_core.cards.phrases import PHRASES
from litlens_core.cards.schema import Field
from litlens_core.cards.vectors import VECTORS
from litlens_core.llm import LLMError, Usage
from litlens_core.references import looks_like_references

log = logging.getLogger("litlens.cards")

router = APIRouter()

#: The best passages taken for each field.
PASSAGES_PER_FIELD = 3

#: Every field but the limitations looks at this many hits, so that passages outside appendices
#: (and ones that are not bibliography) can be preferred and three still be found.
CANDIDATES_PER_FIELD = 8

#: The lead passage is chosen from the paper's first passages, this many.
LEAD_WINDOW = 12

#: The most the model may write for a card, thinking included. A card is about 4.5K tokens in at
#: this source cap, so with this it stays inside Groq's 8K a minute (qwen: 7K input).
CARD_MAX_OUTPUT_TOKENS = 1_000

#: The most the second reader may write: its reasons can run long, but only a line is kept. With
#: its input (at most 16,000 characters, about 4K tokens) this stays inside qwen's 7K a minute.
CHECK_MAX_OUTPUT_TOKENS = 1_500

#: The most passage text sent for a card, in characters (about 4 characters a token).
CARD_SOURCE_CHARS = 18_000

#: Said when no field survived the checks.
EMPTY_MESSAGE = "LitLens could not fill any field from the passages it read, so no card was saved."


def gather(db: UserSupabase, paper: Row, svc: Services) -> list[Source]:
    """The passages a card is written from: the lead, then each field's best, once each.

    The lead is the abstract (or the first passage that reads as prose), not whatever comes
    first. Passages that are mostly bibliography entries are never sent, whatever heading they sit
    under. For every field but the limitations, passages outside appendices are preferred; the
    limitations also get the passages under a heading that names limitations. Rules:
    cards/select.py and references.py.
    """
    paper_id = str(paper["id"])
    collection = str(paper["collection_id"])
    title = str(paper.get("title") or "") or None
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
    outline = [
        (str(r["id"]), int(r["ordinal"]), cast("str | None", r.get("section")))
        for r in db.paper_outline(paper_id)
    ]
    appendix = appendix_chunk_ids(outline, title)
    candidates: dict[Field, list[str]] = {}
    for name in FIELDS:
        hits = db.hybrid_search(
            PHRASES[name],
            VECTORS[name],
            collection,
            PASSAGES_PER_FIELD if name == "limitations" else CANDIDATES_PER_FIELD,
            svc.settings.candidates,
            svc.settings.rrf_k,
            [paper_id],
            None,
        )
        found = [str(hit["chunk_id"]) for hit in hits]
        # A section called "Limitations" first: a search by meaning can miss it.
        candidates[name] = (
            [*limitation_chunk_ids(outline), *found] if name == "limitations" else found
        )
    wanted: set[str] = {c for ids in candidates.values() for c in ids}
    if lead is not None:
        wanted.add(lead)
    if not wanted:
        return []
    rows = {str(r["id"]): r for r in db.chunks_with_papers(sorted(wanted))}
    chosen: list[str] = [lead] if lead is not None and lead in rows else []
    for name in FIELDS:
        usable = [
            c
            for c in candidates[name]
            if c in rows and not looks_like_references(str(rows[c]["text"]))
        ]
        if name != "limitations":
            usable = outside_appendices(usable, appendix, PASSAGES_PER_FIELD)
        for chunk_id in usable:
            if chunk_id not in chosen:
                chosen.append(chunk_id)
    sources = [
        Source(
            number=number,
            chunk_id=chunk_id,
            paper_id=str(rows[chunk_id]["paper_id"]),
            text=str(rows[chunk_id]["text"]),
            page_start=int(rows[chunk_id]["page_start"]),
            page_end=int(rows[chunk_id]["page_end"]),
            section=cast("str | None", rows[chunk_id].get("section")),
            paper_title=str(paper.get("title") or "") or None,
        )
        for number, chunk_id in enumerate(chosen, start=1)
    ]
    return fit_sources(sources, CARD_SOURCE_CHARS)


@dataclass(frozen=True)
class Second:
    """What the second reader said: a note per doubted sentence, and whether it read them all."""

    notes: Mapping[str, str]
    #: "model": every sentence got a verdict. "none": the check did not run or did not finish.
    checked: str
    usage: Usage


NOT_CHECKED = Second({}, "none", Usage())


def second_reading(
    svc: Services, title: str, checked: CheckedCard, by_number: Mapping[int, Source]
) -> Second:
    """Step 7. Never raises and never removes anything: the card is already made."""
    if svc.checker is None or checked.empty:
        return NOT_CHECKED
    items = items_of(checked, {n: s.text for n, s in by_number.items()})
    if too_big(items):
        log.info("card: too much text for one second check")
        return NOT_CHECKED
    svc.step("second")
    try:
        done = svc.checker().structured(
            SUPPORT,
            SupportReply,
            max_tokens=CHECK_MAX_OUTPUT_TOKENS,
            title=title,
            items=render_items(items),
        )
    except Exception as error:  # a warning must never lose a made card, whatever went wrong
        log.info("card: the second check did not run: %s", type(error).__name__)
        return NOT_CHECKED
    notes, whole = doubts(items, done.output)
    return Second(notes, "model" if whole else "none", done.usage)


def stored(
    checked: CheckedCard, by_number: Mapping[int, Source], notes: Mapping[str, str] | None = None
) -> tuple[Row, Row]:
    """The columns of the saved row and the fields as sent to the browser.

    A field's text is its sentences joined; `citations` keeps which passages each sentence
    rests on: {"findings": [{"text": "...", "chunks": ["<chunk id>", ...], "note": "..."}]}.
    `note` is there only for a sentence the second reader doubted (keys are "findings2" style).
    """
    notes = notes or {}
    columns: Row = {}
    citations: Row = {}
    fields: Row = {}
    for name in FIELDS:
        kept = checked.fields[name]
        columns[name] = " ".join(s.text for s in kept) or None
        parts: list[Row] = []
        for i, s in enumerate(kept, start=1):
            part: Row = {"text": s.text, "chunks": [by_number[n].chunk_id for n in s.sources]}
            if f"{name}{i}" in notes:
                part["note"] = notes[f"{name}{i}"]
            parts.append(part)
        if parts:
            citations[name] = parts
        fields[name] = [
            {
                "id": f"{name}{i}",
                "text": p["text"],
                "citations": p["chunks"],
                **({"note": p["note"]} if "note" in p else {}),
            }
            for i, p in enumerate(parts, start=1)
        ]
    columns["citations"] = citations
    columns["left_out"] = list(checked.left_out)
    return columns, fields


def make_card(user: SignedIn, raw_id: str, svc: Services) -> Row:
    """Steps 1 to 7. Raises an API error to refuse; returns the reply for the browser."""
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
        log.warning("a card's database step failed: %s", error)
        raise api_error("supabase_unavailable") from error

    try:
        svc.step("charge")
        try:
            remaining = charge(user.db, "paper_card")
            svc.step("read")
            sources = gather(user.db, paper, svc)
        except SupabaseError as error:
            log.warning("a card's database step failed: %s", error)
            raise api_error("supabase_unavailable") from error
        if not sources:
            return empty_reply(paper_id, remaining, 0)

        svc.step("model")
        try:
            done = client.structured(
                CARD,
                CardFields,
                max_tokens=CARD_MAX_OUTPUT_TOKENS,
                title=str(paper.get("title") or "Untitled paper"),
                sources=render_sources(sources),
            )
        except LLMError as error:
            raise llm.refusal_for(error) from error
        # Both readings happen while the slot is held: it is one card, one charge, one slot.
        svc.step("verify")
        by_number = {s.number: s for s in sources}
        checked = check_card(done.output, {n: s.text for n, s in by_number.items()})
        second = second_reading(
            svc, str(paper.get("title") or "Untitled paper"), checked, by_number
        )
    finally:
        slot.free()

    used = done.usage
    log.info(
        "card: %d sentences removed, %d doubted, second check %s, %d sources sent, "
        "tokens %d in %d out (+%d in %d out to check)",
        len(checked.removed),
        len(second.notes),
        second.checked,
        len(sources),
        used.input_tokens,
        used.output_tokens,
        second.usage.input_tokens,
        second.usage.output_tokens,
    )
    usage.record_tokens(user.db, used + second.usage)
    if checked.empty:
        reply = empty_reply(paper_id, remaining, len(checked.removed))
        reply["usage"] = {"input_tokens": used.input_tokens, "output_tokens": used.output_tokens}
        return reply

    svc.step("save")
    columns, fields = stored(checked, by_number, second.notes)
    columns["checked"] = second.checked
    try:
        user.db.save_card(
            {
                "paper_id": paper_id,
                **columns,
                "model": done.model,
                "prompt_version": CARD.stamp,
                "created_at": datetime.now(UTC).isoformat(),
            }
        )
    except SupabaseError as error:
        log.warning("a card was not saved: %s", error)
        raise api_error("supabase_unavailable") from error

    cited = sorted({n for field in checked.fields.values() for s in field for n in s.sources})
    rows = {
        str(r["id"]): r for r in user.db.chunks_with_papers([by_number[n].chunk_id for n in cited])
    }
    return {
        "status": "made",
        "message": None,
        "paper_id": paper_id,
        "fields": fields,
        "left_out": list(checked.left_out),
        "sources": [_passage(rows[by_number[n].chunk_id]) for n in cited],
        "papers": _papers(rows),
        "removed": len(checked.removed),
        "checked": second.checked,
        "flagged": len(second.notes),
        "remaining": remaining,
        "model": done.model,
        "prompt_version": CARD.stamp,
        "sources_sent": len(sources),
        "usage": {
            "input_tokens": used.input_tokens + second.usage.input_tokens,
            "output_tokens": used.output_tokens + second.usage.output_tokens,
        },
    }


def _papers(rows: Mapping[str, Row]) -> list[Row]:
    found: dict[str, Row] = {}
    for row in rows.values():
        embedded = row.get("papers")
        if isinstance(embedded, dict):
            found[str(row["paper_id"])] = _paper(cast(Row, embedded))
    return list(found.values())


def empty_reply(paper_id: str, remaining: int, removed: int) -> Row:
    return {
        "status": "empty",
        "message": EMPTY_MESSAGE,
        "paper_id": paper_id,
        "fields": {name: [] for name in FIELDS},
        "left_out": [],
        "sources": [],
        "papers": [],
        "removed": removed,
        "checked": "none",
        "flagged": 0,
        "remaining": remaining,
        "model": None,
        "prompt_version": CARD.stamp,
        "sources_sent": 0,
        "usage": None,
    }


@router.post("/papers/{paper_id}/card", response_model=None)
def card_endpoint(paper_id: str, user: CurrentUser) -> Row:
    """Make (or remake) this paper's card. See the module docstring for the steps."""
    return make_card(user, paper_id, services())

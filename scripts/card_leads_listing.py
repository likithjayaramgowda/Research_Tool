"""List what a paper card sends first for each demo paper, with no Groq (slice 3.1, D43).

    uv run python scripts/card_leads_listing.py            # reads hosted (read-only), writes file
    uv run python scripts/card_leads_listing.py --check    # prints it instead of writing

For each of the 30 demo papers: the lead passage the card rules choose (the abstract, else the first
passage that reads as prose), and how many passages count as appendix by heading. A mistake shows as
a lead that is an author list, or an appendix that swallows main text. Nothing is written to hosted.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from litlens_core.cards import LeadCandidate, appendix_chunk_ids, lead_chunk_id

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "evals")]

Row = dict[str, Any]

TOPICS = {
    "RAG and LLM evaluation": "00000000-0000-0000-0000-0000000000de",
    "Exoplanet atmospheres": "00000000-0000-0000-0000-0000000000e1",
    "Remote work": "00000000-0000-0000-0000-0000000000e2",
}
#: The card looks at this many of a paper's first passages for its lead (api/app/cards.py).
LEAD_WINDOW = 12
OUT = ROOT / "docs" / "demo" / "card-lead-passages.md"


def lead_of(chunks: Sequence[Mapping[str, Any]]) -> Row | None:
    """The passage a card leads with, from a paper's passages (the same rule the API uses)."""
    start = sorted(
        (c for c in chunks if not c.get("is_reference")), key=lambda c: int(c["ordinal"])
    )[:LEAD_WINDOW]
    chosen = lead_chunk_id(
        LeadCandidate(str(c["id"]), int(c["ordinal"]), c.get("section"), str(c["text"]))
        for c in start
    )
    return next((dict(c) for c in chunks if str(c["id"]) == chosen), None)


def appendix_headings(chunks: Sequence[Mapping[str, Any]], title: str) -> tuple[int, list[str]]:
    """How many passages are in an appendix, and the headings where its parts start."""
    inside = appendix_chunk_ids(
        [(str(c["id"]), int(c["ordinal"]), c.get("section")) for c in chunks], title
    )
    heads: list[str] = []
    for c in sorted(chunks, key=lambda c: int(c["ordinal"])):
        name = str(c.get("section") or "")
        if str(c["id"]) in inside and name and name not in heads:
            heads.append(name)
    return len(inside), heads


def render_listing(rows: Sequence[Mapping[str, Any]]) -> str:
    """The markdown: one block per paper."""
    out = [
        "# What a paper card sends first, for the 30 demo papers",
        "",
        "Made without Groq by `scripts/card_leads_listing.py` from the stored passages (hosted, "
        "read-only). The lead is the abstract's passage if a section is named Abstract, else the "
        "first passage that reads as prose. The appendix count is by heading, not by position.",
        "",
    ]
    for r in rows:
        lead = cast("Mapping[str, Any] | None", r["lead"])
        out.append(f"## {r['topic']}: {r['title']}")
        if lead is None:
            out.append("- Lead: **none** (no passage of the first dozen reads as prose)")
        else:
            text = " ".join(str(lead["text"]).split())
            out.append(
                f"- Lead: passage {lead['ordinal']}, section "
                f"{lead.get('section') or 'none'!r}, page {lead.get('page_start')}"
            )
            out.append(f"  > {text[:240]}{'…' if len(text) > 240 else ''}")
        count, heads = cast("tuple[int, list[str]]", r["appendix"])
        shown = "; ".join(heads[:6]) + (" …" if len(heads) > 6 else "")
        out.append(f"- Appendix passages: {count}" + (f" (headings: {shown})" if heads else ""))
        out.append("")
    return "\n".join(out)


def export_all() -> list[Row]:
    """Every demo paper with the columns the rules need, from hosted, read-only."""
    import corpus

    rows: list[Row] = []
    for topic, collection in TOPICS.items():
        papers = corpus.hosted(
            "select id, title from public.papers "
            f"where collection_id = '{collection}' and status = 'ready' order by title"
        )
        for paper in papers:
            chunks = corpus.hosted(
                "select id, ordinal, section, page_start, text, is_reference from public.chunks "
                f"where paper_id = '{paper['id']}' order by ordinal"
            )
            rows.append(
                {
                    "topic": topic,
                    "title": paper["title"],
                    "lead": lead_of(chunks),
                    "appendix": appendix_headings(chunks, str(paper["title"])),
                }
            )
    return rows


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--check", action="store_true", help="print, do not write the file")
    args = parser.parse_args(argv)
    text = render_listing(export_all())
    if args.check:
        print(text)
    else:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(text + "\n")
        print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

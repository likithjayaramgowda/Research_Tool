"""A dry run of the bibliography check on the 30 demo papers (slice 3.1, D43).

    uv run python scripts/reference_dry_run.py        # reads hosted, read-only; writes the report

Lists every passage the check would newly mark as references (paper, ordinal, page, first 100
characters), and says whether a published demo answer cites it, whether it holds a gold passage of
the golden question set, and how many of the 79 test questions (60 golden, 19 published) had one in
their top ten. Hosted is only read (read-only transactions). The search itself, which hosted lets
only service_role call, runs on a local copy of the same passages and vectors.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from litlens_core.answer.settings import places_per_paper
from litlens_core.references import looks_like_references

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "evals")]

Row = dict[str, Any]
TOPICS = {
    "RAG and LLM evaluation": "00000000-0000-0000-0000-0000000000de",
    "Exoplanet atmospheres": "00000000-0000-0000-0000-0000000000e1",
    "Remote work": "00000000-0000-0000-0000-0000000000e2",
}
TOP_N = 10
OUT = ROOT / "docs" / "demo" / "reference-check-dry-run.md"
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def newly_marked(chunks: Iterable[Mapping[str, Any]]) -> list[Row]:
    """The passages the check would mark that are not marked now, in reading order."""
    found = [dict(c) for c in chunks if not c["is_reference"] and looks_like_references(c["text"])]
    return sorted(found, key=lambda c: (str(c["paper_id"]), int(c["ordinal"])))


def ids_in(value: object) -> set[str]:
    """Every id-shaped string anywhere inside a JSON value (a published answer's citations)."""
    return set(_UUID.findall(json.dumps(value)))


def search_sql(text: str, vector: Sequence[float], collection: str, papers: Sequence[str]) -> str:
    """The live search as a query: the top ten, narrowed as the app narrows. (Hosted allows it to
    service_role only, so it runs on a local copy of the same passages and vectors.)"""
    literal = "[" + ",".join(f"{v:.7g}" for v in vector) + "]"
    only = "null" if not papers else "array[" + ",".join(f"'{p}'" for p in papers) + "]::uuid[]"
    per = places_per_paper(TOP_N, len(papers)) if len(papers) > 1 else None
    safe = text.replace("'", "''")
    return (
        "select chunk_id from public.hybrid_search("
        f"'{safe}', '{literal}'::extensions.vector, '{collection}'::uuid, {TOP_N}, 20, 60, "
        f"{only}, {'null' if per is None else per})"
    )


def count_hits(tops: Mapping[str, Iterable[str]], marked: set[str]) -> list[str]:
    """The questions whose top ten held one of the newly marked passages."""
    return sorted(q for q, ids in tops.items() if marked & set(ids))


def render(
    titles: Mapping[str, str],
    rows: Sequence[Mapping[str, Any]],
    cited: Mapping[str, str],
    gold: set[str],
    asked: int,
    hit: Mapping[str, Sequence[str]],
) -> str:
    """The report."""
    out = [
        "# Bibliography check: what it would newly mark on the 30 demo papers",
        "",
        "A dry run (`scripts/reference_dry_run.py`). Nothing on hosted was changed.",
        f"- Passages newly marked: **{len(rows)}** in {len({r['paper_id'] for r in rows})} papers.",
        f"- Cited by a published demo answer: **{len(cited)}**"
        + (" (" + "; ".join(f"{t}" for t in cited.values()) + ")" if cited else "")
        + ".",
        f"- Holding a gold passage of the golden set: **{len(gold)}**.",
        f"- Test questions with one in their top ten: **{len(hit)} of {asked}**"
        + (" (" + "; ".join(sorted(hit)) + ")" if hit else "")
        + ".",
        "",
        "| Paper | Ordinal | Page | Starts with | Cited | Gold | In a top ten |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        start = " ".join(str(r["text"]).split())[:100].replace("|", "/")
        key = str(r["id"])
        tops = [q for q, ids in hit.items() if key in ids]
        out.append(
            f"| {titles.get(str(r['paper_id']), '?')[:40]} | {r['ordinal']} | {r['page_start']} "
            f"| {start} | {'yes' if key in cited else 'no'} | {'yes' if key in gold else 'no'} "
            f"| {len(tops)} |"
        )
    return "\n".join(out) + "\n"


def load_locally(papers: Sequence[Row], chunks: Sequence[Row]) -> None:
    """Put the 30 papers and their passages, vectors included, in the LOCAL demo collections."""
    import corpus

    for paper in papers:
        mine = [c for c in chunks if c["paper_id"] == paper["id"]]
        corpus.psql(
            f"begin; delete from public.papers where id = '{paper['id']}'; "
            + corpus.insert_sql("papers", [paper])
            + (corpus.insert_sql("chunks", mine) if mine else "")
            + " commit;"
        )


# ── the I/O part (hosted is only read; the search runs on a local copy) ──────────────────────
def main(argv: Sequence[str] | None = None) -> int:
    import corpus
    import golden

    argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0]).parse_args(argv)
    papers: list[Row] = []
    chunks: list[Row] = []
    for collection in TOPICS.values():
        found = corpus.hosted(
            "select to_jsonb(p) as row from public.papers p "
            f"where p.collection_id = '{collection}' and p.status = 'ready' order by p.title"
        )
        for entry in found:
            paper: Row = entry["row"]
            papers.append(paper)
            got = corpus.hosted(
                "select to_jsonb(k) - 'fts' as row from public.chunks k "
                f"where k.paper_id = '{paper['id']}' order by k.ordinal"
            )
            chunks += [g["row"] for g in got]
    load_locally(papers, chunks)
    titles = {str(p["id"]): str(p["title"]) for p in papers}
    rows = newly_marked(chunks)
    marked = {str(r["id"]) for r in rows}

    answers = corpus.hosted(
        "select position, question, answer, collection_id from public.demo_answers order by 1"
    )
    cited = {
        str(r["id"]): f"{a['question'][:50]}"
        for a in answers
        for r in rows
        if str(r["id"]) in ids_in(a["answer"])
    }

    found_golden = golden.load()
    by_key = corpus.paper_ids([p for p in papers if p.get("arxiv_id") in golden.PAPER_KEYS])
    gold: set[str] = set()
    rag = [c for c in chunks if str(c["paper_id"]) in by_key.values()]
    for item in found_golden.items:
        for g in item.golds:
            gold |= {str(c["id"]) for c in corpus.gold_chunks(rag, by_key[g.paper], g)} & marked

    questions: list[tuple[str, str, list[str]]] = [
        (i.question, TOPICS["RAG and LLM evaluation"], [by_key[k] for k in i.mentions])
        for i in found_golden.items
    ] + [(str(a["question"]), str(a["collection_id"]), []) for a in answers]
    wanted = [q for q, _c, _p in questions]
    corpus.add_vectors(wanted, corpus.hosted_embed)
    known = corpus.read_vectors()
    tops: dict[str, list[str]] = {}
    for question, collection, only in questions:
        sql = search_sql(question, known[question], collection, only)
        tops[question] = [x for x in corpus.psql(sql).splitlines() if x]
    hit = {q: ids for q, ids in tops.items() if marked & set(ids)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(render(titles, rows, cited, gold, len(questions), hit))
    print(f"wrote {OUT}: {len(rows)} passages, {len(hit)} of {len(questions)} questions")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

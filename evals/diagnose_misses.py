"""Where do the gold passages that today's search misses rank? Tuning half only, search only.

Local database, no language model, nothing hosted. Uses today's search (any-word keyword half,
Reciprocal Rank Fusion k = 60) exactly as the API calls it, then again with the candidate limit
lifted so every passage has a rank, and at larger top-N with the candidates raised to match.

    uv run python evals/diagnose_misses.py           # needs `evals/cli.py load` done first

The report half is never read: only the tuning half's questions are asked.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "worker"), str(ROOT / "evals")]

import cli  # noqa: E402
import corpus  # noqa: E402
import golden  # noqa: E402
from litlens_core.answer.settings import (  # noqa: E402
    DEFAULT_CANDIDATES,
    DEFAULT_RRF_K,
    DEFAULT_TOP_N,
    MENTION_CANDIDATES,
    places_per_paper,
)

Row = dict[str, Any]
FUNCTION = corpus.ANY_WORD_FUNCTION
LIFTED = 5_000  # more than the whole collection holds
SIZES = (10, 20, 30, 50)


def search(
    question: str, top: int, candidates: int, papers: list[str], per_paper: int | None
) -> list[Row]:
    """One call of the search, as the API makes it. Rows come back best first."""
    vector = corpus.read_vectors()[question]
    literal = "[" + ",".join(f"{v:.7g}" for v in vector) + "]"
    assert "$q$" not in question
    only = "array[" + ",".join(f"'{p}'" for p in papers) + "]::uuid[]" if papers else "null::uuid[]"
    places = "null" if per_paper is None else str(per_paper)
    sql = (
        "select coalesce(json_agg(t), '[]') from ("
        f"select * from public.{FUNCTION}($q${question}$q$, '{literal}'::extensions.vector, "
        f"'{corpus.DEMO}'::uuid, {top}, {candidates}, {DEFAULT_RRF_K}, {only}, {places})) t;"
    )
    return json.loads(corpus.psql(sql))


def main() -> int:
    found = golden.load()
    items = cli.chosen(found, [], "tune")
    papers, chunks = corpus.read()
    ids = corpus.paper_ids(papers)
    title = {str(p["id"]): str(p["title"])[:28] for p in papers}
    by_id = {str(c["id"]): c for c in chunks}
    out: dict[str, Any] = {"misses": [], "recall": {}}
    totals = {k: [0, 0] for k in SIZES}

    for item in items:
        named = [ids[key] for key in item.mentions]
        for g_number, gold in enumerate(item.golds, start=1):
            holders = {str(c["id"]) for c in corpus.gold_chunks(chunks, ids[gold.paper], gold)}
            hit_at: dict[int, bool] = {}
            today: list[Row] = []
            for k in SIZES:
                # Candidates raised to match: at least k, and the API's own pool for @-questions.
                cand = MENTION_CANDIDATES if len(named) > 1 else max(k, DEFAULT_CANDIDATES)
                rows = search(item.question, k, cand, named, places_per_paper(k, len(named)))
                totals[k][1] += 1
                hit_at[k] = any(str(r["chunk_id"]) in holders for r in rows)
                totals[k][0] += hit_at[k]
                if k == DEFAULT_TOP_N:
                    today = rows
            if any(str(r["chunk_id"]) in holders for r in today):
                continue
            # A miss. Rank it with the limit lifted, within its paper if papers were named.
            full = search(item.question, LIFTED, LIFTED, named, LIFTED if len(named) > 1 else None)
            scope = [r for r in full if str(r["paper_id"]) == ids[gold.paper]] if named else full
            positions = {str(r["chunk_id"]): n for n, r in enumerate(scope, start=1)}
            best = min((positions[h] for h in holders if h in positions), default=None)
            mine = next(
                (
                    r
                    for r in scope
                    if str(r["chunk_id"]) in holders and positions[str(r["chunk_id"])] == best
                ),
                None,
            )
            got = scope[: (best or 1) - 1][:5]
            places = [r for r in today if not named or str(r["paper_id"]) == ids[gold.paper]]
            out["misses"].append(
                {
                    "item": item.id,
                    "gold": g_number,
                    "first_top_n_that_finds_it": next((k for k in SIZES if hit_at[k]), None),
                    "kind": item.kind,
                    "mentions": list(item.mentions),
                    "question": item.question,
                    "gold_chunks": sorted(holders),
                    "keyword_rank": mine["keyword_rank"] if mine else None,
                    "meaning_rank": mine["meaning_rank"] if mine else None,
                    "meaning_similarity": mine["meaning_similarity"] if mine else None,
                    "fused_rank": best,
                    "of": len(scope),
                    "scope": "within its paper" if named else "whole collection",
                    "took_its_place": [
                        {
                            "paper": title[str(r["paper_id"])],
                            "section": by_id[str(r["chunk_id"])]["section"],
                            "kind": by_id[str(r["chunk_id"])]["kind"],
                            "page": by_id[str(r["chunk_id"])]["page_start"],
                            "ordinal": by_id[str(r["chunk_id"])]["ordinal"],
                            "keyword_rank": r["keyword_rank"],
                            "meaning_rank": r["meaning_rank"],
                            "text": " ".join(str(by_id[str(r["chunk_id"])]["text"]).split())[:110],
                        }
                        for r in places
                    ],
                    "today_ids": [str(r["chunk_id"]) for r in today],
                    "gold_ordinal": [by_id[h]["ordinal"] for h in sorted(holders)],
                    "gold_text": " ".join(gold.text.split())[:110],
                    "got_before": [by_id[str(r["chunk_id"])]["ordinal"] for r in got],
                }
            )
    for k, (hit, total) in totals.items():
        out["recall"][k] = {"found": hit, "of": total, "recall": round(hit / total, 3)}
    Path(ROOT / "evals" / ".cache" / "diagnosis-tune.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["recall"]))
    for m in out["misses"]:
        print(
            m["item"],
            m["gold"],
            m["kind"],
            "ranks kw/meaning/fused:",
            m["keyword_rank"],
            m["meaning_rank"],
            f"{m['fused_rank']}/{m['of']}",
            m["scope"],
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

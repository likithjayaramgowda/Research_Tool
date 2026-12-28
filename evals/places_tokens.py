"""How big is the full prompt of a comparison question at N places per paper, and does the
source-length cap (18,000 characters) cut passages off before the model sees them?

Local, no model. Estimates tokens from characters; see the printed ratios.

    uv run python evals/places_tokens.py 5 6 8
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "worker"), str(ROOT / "evals")]

from diagnose_misses import search  # noqa: E402

import cli  # noqa: E402
import corpus  # noqa: E402
import golden  # noqa: E402
from litlens_core.answer import ANSWER, Source, fit_sources, render_sources  # noqa: E402
from litlens_core.answer.settings import (  # noqa: E402
    MAX_OUTPUT_TOKENS,
    MAX_SOURCE_CHARS,
    MENTION_CANDIDATES,  # noqa: E402
)

#: Measured over 17 answered golden questions (120b, answer@4): tokens per character, median.
MEASURED = 0.216
#: The highest ratio among them (4 characters a token).
CAUTIOUS = 0.25


def main(sizes: list[int], cap: int = MAX_SOURCE_CHARS) -> int:
    items: list[golden.Item] = []
    for half in ("tune", "report"):
        items += [i for i in cli.chosen(golden.load(), [], half) if len(i.mentions) > 1]
    papers, chunks = corpus.read()
    ids = corpus.paper_ids(papers)
    by_id = {str(c["id"]): c for c in chunks}
    title = {str(p["id"]): str(p["title"]) for p in papers}
    for size in sizes:
        print(f"--- {size} per paper")
        worst = 0
        for item in items:
            named = [ids[k] for k in item.mentions]
            rows = search(item.question, size * len(named), MENTION_CANDIDATES, named, size)
            sources = [
                Source(
                    number=n,
                    chunk_id=str(r["chunk_id"]),
                    paper_id=str(r["paper_id"]),
                    text=str(by_id[str(r["chunk_id"])]["text"]),
                    page_start=int(by_id[str(r["chunk_id"])]["page_start"]),
                    page_end=int(by_id[str(r["chunk_id"])]["page_end"]),
                    section=by_id[str(r["chunk_id"])]["section"],
                    paper_title=title[str(r["paper_id"])],
                )
                for n, r in enumerate(rows, start=1)
            ]
            kept = fit_sources(sources, cap)
            prompt = len(ANSWER.system) + len(
                ANSWER.user.format(sources=render_sources(kept), question=item.question)
            )
            lost: list[str] = []
            for number, gold in enumerate(item.golds, start=1):
                holders = {str(c["id"]) for c in corpus.gold_chunks(chunks, ids[gold.paper], gold)}
                in_rows = any(s.chunk_id in holders for s in sources)
                in_kept = any(s.chunk_id in holders for s in kept)
                if in_rows and not in_kept:
                    lost.append(f"{item.id}#{number}")
            low, high = round(prompt * MEASURED), round(prompt * CAUTIOUS)
            worst = max(worst, high)
            print(
                f"{item.id}: {len(sources)} found, {len(kept)} fit the cap, {prompt} chars,"
                f" ~{low}-{high} tokens in, +{MAX_OUTPUT_TOKENS} out"
                f"{', CUT BY THE CAP: ' + ' '.join(lost) if lost else ''}"
            )
        print(
            f"largest, cautious: {worst} in + {MAX_OUTPUT_TOKENS} out = {worst + MAX_OUTPUT_TOKENS}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main([int(a) for a in sys.argv[2:]], int(sys.argv[1])))

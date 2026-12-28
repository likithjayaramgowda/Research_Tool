"""Recall of the comparison questions at different numbers of places per named paper.

Local database, no language model. A comparison question names two or more papers with @.

    uv run python evals/places_experiment.py tune 5 6 8 10    # tuning half
    uv run python evals/places_experiment.py report 5 8       # report half: run once, after fixing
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
from litlens_core.answer import Source, fit_sources  # noqa: E402
from litlens_core.answer.settings import (  # noqa: E402
    MAX_SOURCE_CHARS,
    MENTION_CANDIDATES,
    source_chars_for,
)


def recall(half: str, per_paper: int) -> tuple[int, int, list[str]]:
    """Gold passages found among the comparison questions, with the ones found listed."""
    items = [i for i in cli.chosen(golden.load(), [], half) if len(i.mentions) > 1]
    papers, chunks = corpus.read()
    ids = corpus.paper_ids(papers)
    by_id = {str(c["id"]): c for c in chunks}
    found = total = 0
    names: list[str] = []
    for item in items:
        named = [ids[key] for key in item.mentions]
        rows = search(item.question, per_paper * len(named), MENTION_CANDIDATES, named, per_paper)
        # What the app would send: the source-length cap applies, in rank order.
        sources = [
            Source(
                n,
                str(r["chunk_id"]),
                str(r["paper_id"]),
                str(by_id[str(r["chunk_id"])]["text"]),
                1,
                1,
                None,
                None,
            )
            for n, r in enumerate(rows, start=1)
        ]
        cap = (
            source_chars_for(10, MAX_SOURCE_CHARS, len(named))
            if per_paper != 5
            else MAX_SOURCE_CHARS
        )
        got = {s.chunk_id for s in fit_sources(sources, cap)}
        for number, gold in enumerate(item.golds, start=1):
            holders = {str(c["id"]) for c in corpus.gold_chunks(chunks, ids[gold.paper], gold)}
            total += 1
            if holders & got:
                found += 1
                names.append(f"{item.id}#{number}")
    return found, total, names


def main(argv: list[str]) -> int:
    half = argv[0]
    for size in argv[1:]:
        found, total, names = recall(half, int(size))
        print(f"{half} per paper {size}: {found}/{total}  {' '.join(names)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

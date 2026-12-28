"""Chunker v1, measured before it is released: what does each part of it do to recall?

Local database only, no language model, nothing written to production. The passages are the
exported demo passages (v0), so every variant keeps every chunk id; only what sits beside the
passages changes, exactly as the in-place upgrade would change it.

  a  today                                  (as exported)
  b  end matter flagged                     (is_reference, by section heading)
  c  b + the header in keyword search only  (chunks.header, weight D in fts)
  d  b + the header in the embedded text    (the short header; vectors from header_vectors.py)
  e  b + both

    uv run python evals/header_experiment.py tune            # a to e, the tuning half
    uv run python evals/header_experiment.py report a e      # the report half, ONCE, for these

Recall is the harness's own: gold passages among the top 10 of the real search path (@-mentions
and all), keyword search matching any word, no minimum similarity.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "worker"), str(ROOT / "evals")]

import header_vectors  # noqa: E402

import cli  # noqa: E402
import corpus  # noqa: E402
import golden  # noqa: E402
import metrics  # noqa: E402
import runner  # noqa: E402
from litlens_core.answer import AnswerSettings  # noqa: E402
from litlens_core.chunking_v1 import header, is_end_matter  # noqa: E402

Row = dict[str, Any]
#: variant -> (flag end matter, header in keyword search, header in the embedded text)
VARIANTS: dict[str, tuple[bool, bool, bool]] = {
    "a": (False, False, False),
    "b": (True, False, False),
    "c": (True, True, False),
    "d": (True, False, True),
    "e": (True, True, True),
}
OUT = ROOT / "evals" / "results"


def end_matter_ids(papers: list[Row], chunks: list[Row]) -> list[str]:
    return [str(c["id"]) for c in chunks if is_end_matter(c["section"])]


def set_up(variant: str, run: Callable[[str], str] = corpus.psql) -> dict[str, Any]:
    """Make the local demo collection look like this variant. Returns what was changed."""
    flag, keyword, meaning = VARIANTS[variant]
    corpus.load()  # back to exactly what production has
    papers, chunks = corpus.read()
    title = {str(p["id"]): str(p["title"]) for p in papers}
    sql = ["begin;"]
    flagged: list[str] = []
    if flag:
        flagged = end_matter_ids(papers, chunks)
        listed = ",".join(f"'{i}'" for i in flagged)
        sql.append(f"update public.chunks set is_reference = true where id in ({listed});")
    if keyword:
        rows = [
            {"id": c["id"], "header": header(title[str(c["paper_id"])], c["section"])}
            for c in chunks
        ]
        sql.append(
            "update public.chunks c set header = n.header from jsonb_to_recordset("
            f"$j${json.dumps(rows)}$j$) as n(id uuid, header text) where c.id = n.id;"
        )
    if meaning:
        vectors = json.loads(header_vectors.OUT.read_text())
        rows = [
            {"id": i, "embedding": "[" + ",".join(f"{x:.7g}" for x in v) + "]"}
            for i, v in vectors.items()
        ]
        sql.append(
            "update public.chunks c set embedding = n.embedding::extensions.vector "
            f"from jsonb_to_recordset($j${json.dumps(rows)}$j$) as n(id uuid, embedding text) "
            "where c.id = n.id;"
        )
    sql.append("commit;")
    run("\n".join(sql))
    return {"flagged": flagged}


def measure(items: list[golden.Item]) -> Row:
    papers, _ = corpus.read()
    ids = corpus.paper_ids(papers)
    svc = cli.services(corpus.read_vectors(), None, AnswerSettings(min_similarity=0.0, top_n=10))
    db = cli.database("any")
    got = {i.id: runner.retrieve(i, db, svc, ids) for i in items}
    kinds = {i.id: i.kind for i in items}
    comparison = {q: r for q, r in got.items() if kinds[q] == "comparison"}
    return {
        "recall": metrics.recall(got),
        "comparison": metrics.recall(comparison),
        "found": {q: r["found"] for q, r in got.items()},
        "best_similarity": {q: r["best_similarity"] for q, r in got.items()},
    }


def gold_flagged(flagged: list[str]) -> list[str]:
    """Any flagged passage that holds a gold passage, in either half. Must be empty."""
    papers, chunks = corpus.read()
    ids = corpus.paper_ids(papers)
    found = golden.load()
    hit: list[str] = []
    for item in found.items:
        for gold in item.golds:
            for c in corpus.gold_chunks(chunks, ids[gold.paper], gold):
                if str(c["id"]) in flagged:
                    hit.append(f"{item.id}:{c['id']}")
    return hit


def lost(before: Row, after: Row) -> list[str]:
    """Questions with a gold passage found before and not after, with which one."""
    out: list[str] = []
    for q, was in before["found"].items():
        now = after["found"][q]
        out += [
            f"{q}#{n + 1}" for n, (w, h) in enumerate(zip(was, now, strict=True)) if w and not h
        ]
    return out


def show(name: str, r: Row) -> None:
    rec, cmp_ = r["recall"], r["comparison"]
    print(
        f"{name}: found {round(rec['recall'] * rec['gold_passages'])}/{rec['gold_passages']} "
        f"(recall {rec['recall']:.3f}), complete {rec['complete']:.3f}; "
        f"comparison {round(cmp_['recall'] * cmp_['gold_passages'])}/{cmp_['gold_passages']}; "
        f"missed {rec['missed']}"
    )


def main(argv: list[str]) -> int:
    half, variants = argv[0], argv[1:] or list(VARIANTS)
    if half not in ("tune", "report"):
        raise SystemExit("usage: header_experiment.py tune | report <variants>")
    items = cli.chosen(golden.load(), [], half)
    results: dict[str, Row] = {}
    for v in variants:
        changed = set_up(v)
        results[v] = measure(items) | {"flagged": changed["flagged"]}
        show(f"{half} {v}", results[v])
    base = results.get("a")
    for v, r in results.items():
        if base and v != "a":
            print(f"{half} {v}: found before, missed now: {lost(base, r) or 'none'}")
            print(f"{half} {v}: found now, missed before: {lost(r, base) or 'none'}")
    print("gold passages flagged:", gold_flagged(end_matter_ids(*corpus.read())) or "none")
    OUT.mkdir(exist_ok=True)
    (OUT / f"header-experiment-{half}.json").write_text(json.dumps(results, indent=1) + "\n")
    corpus.load()  # leave the local database as production has it
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

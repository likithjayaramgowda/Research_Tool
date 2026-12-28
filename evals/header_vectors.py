"""Vectors for the chunker-v1 header experiment: every demo passage embedded WITH its short header.

The hosted `embed` function, through the Modal worker, like the question vectors (vectors from
different gte-small runtimes must never be mixed). Reads and computes only; nothing is written to
production. First it embeds a few passages WITHOUT a header and compares them with the stored
vectors, to prove this path gives the same numbers production's stored vectors have.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "worker"), str(ROOT / "evals")]

import corpus  # noqa: E402
from litlens_core.chunking_v1 import embedding_text  # noqa: E402
from litlens_worker.tokens import count_tokens  # noqa: E402

OUT = corpus.CACHE / "header-vectors.json"
GROUP = 40


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


def stored(vector: object) -> list[float]:
    return json.loads(vector) if isinstance(vector, str) else list(vector)  # type: ignore[arg-type]


def main() -> int:
    from litlens_worker import app as modal_app

    papers, chunks = corpus.read()
    title = {str(p["id"]): str(p["title"]) for p in papers}
    texts = {
        str(c["id"]): embedding_text(
            title[str(c["paper_id"])], c["section"], c["text"], count_tokens
        )
        for c in chunks
    }
    done: dict[str, list[float]] = json.loads(OUT.read_text()) if OUT.exists() else {}
    todo = [i for i in texts if i not in done]
    with modal_app.app.run():
        probe = chunks[:6]
        again = modal_app.embed_questions.remote([str(c["text"]) for c in probe])
        sims = [cosine(stored(c["embedding"]), v) for c, v in zip(probe, again, strict=True)]
        print("same passages, no header, against the stored vectors: min cosine", min(sims))
        for start in range(0, len(todo), GROUP):
            ids = todo[start : start + GROUP]
            vectors = modal_app.embed_questions.remote([texts[i] for i in ids])
            done.update(zip(ids, vectors, strict=True))
            OUT.write_text(json.dumps(done))
            print(f"{len(done)}/{len(texts)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

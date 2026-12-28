"""Give papers that are already processed their chunker-v1 headers, without parsing them again.

Why this exists: a paper processed by chunker v0 has passages with no header, and some of its
end matter (acknowledgements, data availability) can still win a place in the top ten. Re-running
the paper would make new passages with new ids, and published demo answers cite the old ids. This
keeps every passage exactly as it is and changes only what sits beside it.

Only stored rows are read: no PDF, no parser, no Modal. For each passage of a paper still marked
`v0` it
  * fills `header` ("title - section"),
  * embeds the SHORT header and the passage again (the one thing here that costs anything),
  * flags it `is_reference` if its section heading is end matter, unless a published answer cites
    it (that passage is listed in the result instead, and left searchable), and
  * sets `chunker_version` to `v0+header`.
It never touches `text`, `ordinal`, the pages or the boxes, and never the chunk's id.

Safe to run again: only passages still at `v0` are looked at, so a run that stopped half way
carries on where it stopped. It is a dry run unless `write=True`.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Literal, Protocol, TypedDict

from litlens_core.chunking import TokenCounter
from litlens_core.chunking_v1 import embedding_text, header, is_end_matter
from litlens_worker.embedder import Embedder
from litlens_worker.pipeline import vector_text
from litlens_worker.store import Row

log = logging.getLogger("litlens.worker")

FROM_VERSION = "v0"
TO_VERSION = "v0+header"
#: Passages embedded, then written, before the next group: a stopped run loses at most this many.
GROUP = 20

Result = Literal["would_upgrade", "upgraded", "nothing_to_do", "skipped", "gone", "error"]


class Outcome(TypedDict):
    result: Result
    passages: int
    #: Passages flagged (dry run: that would be flagged) as end matter.
    flagged: int
    #: End-matter passages a published answer cites. They were NOT flagged.
    cited_end_matter: list[str]


class HeaderStore(Protocol):
    def paper(self, paper_id: str) -> Row | None: ...
    def chunks_at(self, paper_id: str, version: str) -> list[Row]: ...
    def cited_chunk_ids(self) -> set[str]: ...
    def update_chunk(self, chunk_id: str, values: Mapping[str, object]) -> bool: ...
    def papers_with_chunker(self, version: str, collection_id: str | None = None) -> list[str]: ...


def upgrade_one(
    store: HeaderStore,
    embedder: Embedder,
    count: TokenCounter,
    paper_id: str,
    cited: set[str],
    *,
    write: bool = False,
) -> Outcome:
    def outcome(
        result: Result, chunks: int = 0, flagged: int = 0, kept: list[str] | None = None
    ) -> Outcome:
        return Outcome(result=result, passages=chunks, flagged=flagged, cited_end_matter=kept or [])

    paper = store.paper(paper_id)
    if paper is None:
        return outcome("gone")
    if paper["status"] != "ready":
        return outcome("skipped")  # its own processing run writes the headers
    chunks = store.chunks_at(paper_id, FROM_VERSION)
    if not chunks:
        return outcome("nothing_to_do")
    title = str(paper.get("title") or "") or None

    def wanted(chunk: Row) -> bool:
        return is_end_matter(chunk["section"]) and not chunk["is_reference"]

    kept = [str(c["id"]) for c in chunks if wanted(c) and str(c["id"]) in cited]
    flagged = sum(wanted(c) and str(c["id"]) not in cited for c in chunks)
    if not write:
        return outcome("would_upgrade", len(chunks), flagged, kept)

    for start in range(0, len(chunks), GROUP):
        group = chunks[start : start + GROUP]
        texts = [embedding_text(title, c["section"], str(c["text"]), count) for c in group]
        model, vectors = embedder.embed(texts, lambda _: None)
        for chunk, vector in zip(group, vectors, strict=True):
            if chunk["embedding_model"] != model:
                # Vectors from different models must never share a table (R15).
                raise RuntimeError(f"embedder {model!r} is not {chunk['embedding_model']!r}")
            values: dict[str, object] = {
                "header": header(title, chunk["section"]),
                "embedding": vector_text(vector),
                "chunker_version": TO_VERSION,
            }
            if wanted(chunk) and str(chunk["id"]) not in cited:
                values["is_reference"] = True
            if not store.update_chunk(str(chunk["id"]), values):
                return outcome("gone", len(chunks), flagged, kept)
    log.info("paper %s: %d passages given headers, %d flagged", paper_id, len(chunks), flagged)
    return outcome("upgraded", len(chunks), flagged, kept)


def upgrade_all(
    store: HeaderStore,
    embedder: Embedder,
    count: TokenCounter,
    collection_id: str | None = None,
    *,
    write: bool = False,
) -> dict[str, Outcome]:
    """Every ready paper (of one collection, if given) that still has `v0` passages."""
    cited = store.cited_chunk_ids()
    results: dict[str, Outcome] = {}
    for paper_id in store.papers_with_chunker(FROM_VERSION, collection_id):
        try:
            results[paper_id] = upgrade_one(store, embedder, count, paper_id, cited, write=write)
        except Exception as error:  # one paper's fault must not stop the others
            log.warning("paper %s: %s", paper_id, type(error).__name__)
            results[paper_id] = Outcome(result="error", passages=0, flagged=0, cited_end_matter=[])
    return results

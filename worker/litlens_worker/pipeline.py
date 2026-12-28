"""One paper, from a stored PDF to embedded chunks. Plain Python: no Modal in here.

Stages, as the student sees them: parsing (progress 5 to 55), chunking (60), embedding
(65 to 95), then ready (100). A paper may be deleted at any moment; every progress write also
asks whether it still exists, and the chunks are written in one transaction that refuses a
deleted paper.

Running a paper again is safe: its chunks are replaced, never added to.

Logs carry ids, counts and timings. Never the paper's text, and never a key.
"""

from __future__ import annotations

import logging
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal, cast

from litlens_core.chunking import Chunk, Chunker, TokenCounter
from litlens_core.chunking_v1 import embedding_text, header
from litlens_core.document import Author, ParsedDocument, Parser, Progress
from litlens_worker.arxiv import ArxivLookup, ArxivRecord, NoLookup, find_arxiv_id
from litlens_worker.embedder import Embedder
from litlens_worker.errors import PaperGoneError, Reason, RefusedError
from litlens_worker.preflight import check_pdf
from litlens_worker.store import Row, Store

log = logging.getLogger("litlens.worker")

#: Statuses a job may start from: waiting, mid-way after a crash, or done and being re-run.
RUNNABLE = frozenset({"uploaded", "reading", "parsing", "chunking", "embedding", "ready", "failed"})


@dataclass
class Outcome:
    result: Literal["ready", "failed", "gone", "skipped"]
    reason: Reason | None = None
    #: Skipped because published demo answers cite this paper's passages.
    cited_by_demo: bool = False
    #: Numbers for the logs and the slice report.
    stats: dict[str, Any] = field(default_factory=dict[str, Any])


def vector_text(vector: list[float]) -> str:
    """pgvector's text form; seven significant figures is all a 4-byte float holds."""
    return "[" + ",".join(f"{value:.7g}" for value in vector) + "]"


def chunk_row(
    chunk: Chunk, vector: list[float], model: str, chunker_version: str, head: str = ""
) -> Row:
    """One chunk as stored. `text` is the passage alone; the header has its own column."""
    return {
        "ordinal": chunk.ordinal,
        "section": chunk.section,
        "kind": chunk.kind,
        "is_reference": chunk.is_reference,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
        "text": chunk.text,
        "header": head,
        "bboxes": [
            {"page": b.page, "x0": b.x0, "y0": b.y0, "x1": b.x1, "y1": b.y1} for b in chunk.boxes
        ],
        "embedding": vector_text(vector),
        "embedding_model": model,
        "chunker_version": chunker_version,
    }


def author_row(author: Author) -> Row:
    """One author as stored. `full` only when the source gave a name we had to split."""
    row: Row = {"family": author.family, "given": author.given}
    if author.full is not None:
        row["full"] = author.full
    return row


def metadata_values(
    document: ParsedDocument,
    current_title: object,
    arxiv: ArxivRecord | None = None,
    earlier_sources: object = None,
    arxiv_id: str | None = None,
) -> Row:
    """Only what a source actually said (D20), and which source, in `metadata_sources`.

    arXiv, when the paper printed its ID, is the official source: its authors and year replace
    the PDF's. Its title is used only if the PDF gave none. Everything else stays what the PDF
    showed. A title the student already has is never replaced. A field neither source has is not
    written, so it stays empty.
    """
    found = document.metadata
    values: Row = {}
    # A run again that finds less than the last one must not forget where a kept value came from.
    sources: dict[str, str] = {}
    if isinstance(earlier_sources, dict):
        sources.update(cast(dict[str, str], earlier_sources))

    def put(field_name: str, value: object, source: str) -> None:
        values[field_name] = value
        sources[field_name] = source

    if not current_title:
        if found.title:
            put("title", found.title, "pdf")
        elif arxiv and arxiv.title:
            put("title", arxiv.title, "arxiv")
    if arxiv and arxiv.authors:
        put("authors", [author_row(a) for a in arxiv.authors], "arxiv")
    elif found.authors:
        put("authors", [author_row(a) for a in found.authors], "pdf")
    if arxiv and arxiv.year:
        put("year", arxiv.year, "arxiv")
    elif found.year:
        put("year", found.year, "pdf")
    if found.journal:
        put("journal", found.journal, "pdf")
    if found.doi:
        put("doi", found.doi, "pdf")
    if arxiv_id:
        put("arxiv_id", arxiv_id, "pdf")
    if sources:
        values["metadata_sources"] = sources
    return values


@dataclass
class Pipeline:
    store: Store
    #: First choice, then the one to turn to if it fails.
    parser: Parser
    fallback: Parser | None
    chunker: Chunker
    count: TokenCounter
    embedder: Embedder
    #: arXiv's API, for papers that print their arXiv ID. Never fails a paper.
    arxiv: ArxivLookup = field(default_factory=NoLookup)
    #: Called after every progress write; local runs use it to slow down so stages can be seen.
    after_update: Callable[[], None] = lambda: None

    def process(self, paper_id: str, last_attempt: bool = False) -> Outcome:
        """Process one paper. Raises only for faults worth another attempt."""
        paper = self.store.paper(paper_id)
        if paper is None:
            return Outcome("gone")
        if paper["status"] not in RUNNABLE:
            # Still "uploading": no job should exist, and the file may be half there.
            return Outcome("skipped")
        # A demo paper of any topic (D40) is stored under demo/; a student cannot make that path.
        if str(paper.get("storage_path", "")).startswith("demo/") and (
            self.store.has_published_answers(paper_id)
        ):
            # New passages get new ids, and the published answers cite the old ones.
            log.warning("paper %s not processed again: published answers cite it", paper_id)
            return Outcome("skipped", cited_by_demo=True)
        try:
            return self._run(paper_id, paper, last_attempt)
        except PaperGoneError:
            log.info("paper %s was deleted while being processed", paper_id)
            return Outcome("gone")
        except RefusedError as refusal:
            if refusal.reason == "file_larger_than_declared":
                self.store.remove_file(str(paper["storage_path"]))
            if not self.store.update_paper(paper_id, {"status": "failed", "error": refusal.reason}):
                # A deletion removes the file too, so it can first look like a missing file.
                log.info("paper %s was deleted while being processed", paper_id)
                return Outcome("gone")
            log.info("paper %s refused: %s", paper_id, refusal.reason)
            return Outcome("failed", refusal.reason)

    def _set(self, paper_id: str, values: Row) -> None:
        if not self.store.update_paper(paper_id, values):
            raise PaperGoneError
        self.after_update()

    def _progress(self, paper_id: str, low: int, high: int) -> Progress:
        """Report a stage's own 0-to-1 progress as its slice of the paper's 0 to 100."""
        last = low

        def report(fraction: float) -> None:
            nonlocal last
            now = low + int((high - low) * min(max(fraction, 0.0), 1.0))
            if now > last:
                last = now
                self._set(paper_id, {"progress": now})

        return report

    def _run(self, paper_id: str, paper: Row, last_attempt: bool) -> Outcome:
        started = time.perf_counter()
        self._set(paper_id, {"status": "parsing", "progress": 5, "error": None})

        data = self.store.download(str(paper["storage_path"]))
        if data is None:
            raise RefusedError("file_missing")
        # The real size, checked again here (open item 13): a signed upload URL stays usable for
        # two hours, so the file can be swapped after the database approved it.
        if len(data) > int(paper["file_size_bytes"]):
            raise RefusedError("file_larger_than_declared")
        pages = check_pdf(data)
        self._set(paper_id, {"page_count": pages})

        parse_started = time.perf_counter()
        document = self._parse(data, pages, self._progress(paper_id, 5, 55), last_attempt)
        parse_seconds = time.perf_counter() - parse_started

        self._set(paper_id, {"status": "chunking", "progress": 60})
        chunks = self.chunker.chunk(document.blocks, self.count)
        if not chunks:
            raise RefusedError("no_text")

        # The paper's title as it will end up (D20, D33) goes into every header, so look it up
        # before embedding: an arXiv title may arrive here, and the PDF's own title never replaces
        # one the student already has.
        arxiv_id = find_arxiv_id(document.blocks)
        record = self.arxiv.lookup(arxiv_id) if arxiv_id else None
        values = metadata_values(
            document, paper.get("title"), record, paper.get("metadata_sources"), arxiv_id
        )
        title = str(values.get("title") or paper.get("title") or "") or None

        self._set(paper_id, {"status": "embedding", "progress": 65})
        embed_started = time.perf_counter()
        model, vectors = self.embedder.embed(
            [embedding_text(title, chunk.section, chunk.text, self.count) for chunk in chunks],
            self._progress(paper_id, 65, 95),
        )
        embed_seconds = time.perf_counter() - embed_started

        rows = [
            chunk_row(chunk, vector, model, self.chunker.version, header(title, chunk.section))
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        if not self.store.replace_chunks(paper_id, rows):
            raise PaperGoneError
        self._set(
            paper_id,
            {
                "status": "ready",
                "progress": 100,
                **values,
            },
        )
        tokens = [self.count(chunk.text) for chunk in chunks]
        found = document.metadata
        stats = {
            "parser": document.parser,
            "pages": pages,
            "bytes": len(data),
            "chunks": len(chunks),
            "tables": sum(c.kind == "table" for c in chunks),
            "reference_chunks": sum(c.is_reference for c in chunks),
            "tokens_min": min(tokens),
            "tokens_median": int(statistics.median(tokens)),
            "tokens_max": max(tokens),
            "parse_seconds": round(parse_seconds, 1),
            "embed_seconds": round(embed_seconds, 1),
            "total_seconds": round(time.perf_counter() - started, 1),
            "title_found": found.title is not None,
            "doi_found": found.doi is not None,
            "arxiv_id_found": arxiv_id is not None,
            "arxiv_answered": record is not None,
        }
        log.info("paper %s ready: %s", paper_id, stats)
        return Outcome("ready", stats=stats)

    def _parse(
        self, data: bytes, pages: int, on_progress: Progress, last_attempt: bool
    ) -> ParsedDocument:
        # On the last attempt, go straight to the fallback: if the first parser keeps killing the
        # process (memory, time), nothing is caught and only skipping it helps.
        if self.fallback is None:
            return self.parser.parse(data, pages, on_progress)
        if not last_attempt:
            try:
                return self.parser.parse(data, pages, on_progress)
            except (PaperGoneError, RefusedError):
                raise
            except Exception as error:  # any fault in the first parser earns the second a turn
                log.warning("first parser failed (%s); using the fallback", type(error).__name__)
        return self.fallback.parse(data, pages, on_progress)

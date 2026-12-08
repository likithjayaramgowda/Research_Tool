"""A pretend Supabase and parsers for the worker's unit tests."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pdfs
from litlens_core.chunking import ChunkerV0
from litlens_core.document import Block, Box, Metadata, ParsedDocument, Progress
from litlens_worker.pipeline import Pipeline
from litlens_worker.store import Job, Row
from litlens_worker.tokens import count_tokens

PAPER = "33333333-3333-3333-3333-333333333333"
PATH = f"user/{PAPER}.pdf"


@dataclass
class FakeStore:
    """One paper, its file, and the queue. `log` records what the worker did, in order."""

    data: bytes | None = field(default_factory=pdfs.normal)
    row: Row | None = None
    jobs: list[Job] = field(default_factory=list[Job])
    log: list[str] = field(default_factory=list[str])
    writes: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    chunks: list[Row] = field(default_factory=list[Row])
    #: Whether published demo answers cite this paper.
    cited: bool = False
    #: Called before each paper write, so a test can delete the paper at a chosen moment.
    before_write: Callable[[Mapping[str, Any]], None] = lambda _: None

    def __post_init__(self) -> None:
        if self.row is None:
            self.row = {
                "id": PAPER,
                "status": "uploaded",
                "storage_path": PATH,
                "file_size_bytes": len(self.data or b"") or 1,
                "title": None,
            }

    def delete(self) -> None:
        self.row = None
        self.chunks = []

    def paper(self, paper_id: str) -> Row | None:
        self.log.append("paper")
        return dict(self.row) if self.row else None

    def update_paper(self, paper_id: str, values: Mapping[str, Any]) -> bool:
        self.before_write(values)
        if self.row is None:
            self.log.append("write-missed")
            return False
        self.row.update(values)
        self.writes.append(dict(values))
        return True

    def papers_missing_metadata(self) -> list[str]:
        return [PAPER] if self.row else []

    def download(self, path: str) -> bytes | None:
        self.log.append("download")
        return self.data

    def remove_file(self, path: str) -> None:
        self.log.append(f"remove {path}")
        self.data = None

    def replace_chunks(self, paper_id: str, rows: list[Row]) -> bool:
        self.log.append("replace")
        if self.row is None:
            return False
        self.chunks = rows
        return True

    def has_published_answers(self, paper_id: str) -> bool:
        self.log.append("cited?")
        return self.cited

    # ── queue ───────────────────────────────────────────────────────────────────────────────
    def read(self, visibility_seconds: int, only_paper: str | None = None) -> Job | None:
        return self.jobs.pop(0) if self.jobs else None

    def done(self, msg_id: int) -> None:
        self.log.append(f"done {msg_id}")

    def retry(self, msg_id: int, delay_seconds: int) -> None:
        self.log.append(f"retry {msg_id} {delay_seconds}")

    def waiting(self) -> int:
        return len(self.jobs)


@dataclass
class FakeParser:
    name: str = "first"
    error: Exception | None = None
    blocks: Sequence[Block] = (
        Block("body", "Something was studied.", (Box(1, 0, 0, 1, 1),), "Abstract"),
        Block("body", "It was measured.", (Box(2, 0, 0, 1, 1),), "1 Introduction"),
    )
    metadata: Metadata = Metadata()
    calls: int = 0

    def parse(self, data: bytes, page_count: int, on_progress: Progress) -> ParsedDocument:
        self.calls += 1
        on_progress(0.5)
        if self.error:
            raise self.error
        on_progress(1.0)
        return ParsedDocument(tuple(self.blocks), page_count, self.metadata, self.name)


@dataclass
class FakeEmbedder:
    error: Exception | None = None
    texts: list[str] = field(default_factory=list[str])

    def embed(
        self, texts: Sequence[str], on_progress: Callable[[float], None]
    ) -> tuple[str, list[list[float]]]:
        if self.error:
            raise self.error
        for i, text in enumerate(texts):
            self.texts.append(text)
            on_progress((i + 1) / len(texts))
        return "test-model", [[0.5, 0.25] for _ in texts]


def pipeline(
    store: FakeStore,
    parser: FakeParser | None = None,
    fallback: FakeParser | None = None,
    embedder: FakeEmbedder | None = None,
) -> Pipeline:
    return Pipeline(
        store=store,
        parser=parser or FakeParser(),
        fallback=fallback,
        chunker=ChunkerV0(),
        count=count_tokens,
        embedder=embedder or FakeEmbedder(),
    )

"""Fill in authors, year and title for papers that are ready and still lack them.

Why this exists: metadata is written once, when a paper is processed. A paper processed before the
arXiv lookup was deployed (found on production, 2026-12-07) stays empty for good. This asks again.

It changes nothing but those three fields and where they came from, and only where they are empty.
No chunk is touched and nothing is embedded, so saved answers keep pointing at the same passages.
Only the PDF's text layer is read (pypdfium2, no models), to find the arXiv ID it prints.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Literal, Protocol, cast

from litlens_core.document import Parser
from litlens_worker.arxiv import ArxivLookup, find_arxiv_id
from litlens_worker.pipeline import author_row
from litlens_worker.preflight import check_pdf
from litlens_worker.store import Row, Store

log = logging.getLogger("litlens.worker")

#: arXiv's API terms: no more than one request every three seconds.
ARXIV_PAUSE_S = 3.0

Result = Literal[
    "filled", "nothing_to_fill", "no_arxiv_id", "no_answer", "skipped", "gone", "error"
]


class BackfillStore(Store, Protocol):
    def papers_missing_metadata(self) -> list[str]: ...


def _values(paper: Row, title: str | None, authors: list[Row], year: int | None) -> Row:
    """Only the empty fields arXiv can fill, each with its source (D20, D33)."""
    found = {"title": title, "authors": authors, "year": year}
    values: Row = {name: value for name, value in found.items() if value and not paper.get(name)}
    if values:
        sources = cast(dict[str, str], paper.get("metadata_sources") or {})
        values["metadata_sources"] = {**sources, **dict.fromkeys(values, "arxiv")}
    return values


def refresh_one(store: Store, parser: Parser, arxiv: ArxivLookup, paper_id: str) -> Result:
    paper = store.paper(paper_id)
    if paper is None:
        return "gone"
    if paper["status"] != "ready":
        return "skipped"  # its own processing run writes the metadata
    data = store.download(str(paper["storage_path"]))
    # A file that grew since it was approved is not the file that was processed (open item 13).
    if data is None or len(data) > int(paper["file_size_bytes"]):
        return "skipped"
    document = parser.parse(data, check_pdf(data), lambda _fraction: None)
    arxiv_id = find_arxiv_id(document.blocks)
    if arxiv_id is None:
        return "no_arxiv_id"
    record = arxiv.lookup(arxiv_id)
    if record is None:
        return "no_answer"
    values = _values(paper, record.title, [author_row(a) for a in record.authors], record.year)
    if not values:
        return "nothing_to_fill"
    return "filled" if store.update_paper(paper_id, values) else "gone"


def refresh_all(
    store: BackfillStore,
    parser: Parser,
    arxiv: ArxivLookup,
    sleep: Callable[[float], None] = time.sleep,
) -> dict[str, Result]:
    """Every ready paper that lacks authors or a year. One bad paper never stops the rest."""
    results: dict[str, Result] = {}
    for number, paper_id in enumerate(store.papers_missing_metadata()):
        if number:
            sleep(ARXIV_PAUSE_S)
        try:
            results[paper_id] = refresh_one(store, parser, arxiv, paper_id)
        except Exception as error:
            # The type only: a fault's text may quote the paper.
            log.warning("metadata for paper %s failed: %s", paper_id, type(error).__name__)
            results[paper_id] = "error"
        log.info("metadata for paper %s: %s", paper_id, results[paper_id])
    return results

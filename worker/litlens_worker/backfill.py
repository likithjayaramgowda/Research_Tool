"""Fill in authors, year, title and arXiv ID for ready papers that still lack them.

Why this exists: metadata is written once, when a paper is processed. A paper processed before the
arXiv lookup was deployed (found on production, 2026-12-07) stays empty for good. This asks again.

It changes nothing but those four fields and where they came from, and only where they are empty.
No chunk is touched and nothing is embedded, so saved answers keep pointing at the same passages.
Only the PDF's text layer is read (pypdfium2, no models), to find the arXiv ID it prints, and only
for a paper that has no arXiv ID yet; one that has its ID (a demo paper's comes from the list) is
asked about at arXiv straight away.

It is a dry run unless `write=True`: it says what it would fill and changes nothing. The values go
back to the caller; the log gets only paper ids and field names.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Literal, Protocol, TypedDict, cast

from litlens_core.document import Parser
from litlens_worker.arxiv import ArxivLookup, find_arxiv_id
from litlens_worker.pipeline import author_row
from litlens_worker.preflight import check_pdf
from litlens_worker.store import Row, Store

log = logging.getLogger("litlens.worker")

#: arXiv's API terms: no more than one request every three seconds.
ARXIV_PAUSE_S = 3.0

Result = Literal[
    "would_fill",
    "filled",
    "nothing_to_fill",
    "no_arxiv_id",
    "no_answer",
    "skipped",
    "gone",
    "error",
]


class Outcome(TypedDict):
    result: Result
    #: The empty fields arXiv can fill (dry run) or has filled; {} for every other result.
    fills: Row


class BackfillStore(Store, Protocol):
    def papers_missing_metadata(self) -> list[str]: ...


def _values(paper: Row, found: Row, source: str) -> Row:
    """Only the empty fields among those found, each with where it came from (D20, D33)."""
    values: Row = {name: value for name, value in found.items() if value and not paper.get(name)}
    if values:
        sources = cast(dict[str, str], paper.get("metadata_sources") or {})
        values["metadata_sources"] = {**sources, **dict.fromkeys(values, source)}
    return values


def refresh_one(
    store: Store, parser: Parser, arxiv: ArxivLookup, paper_id: str, *, write: bool = False
) -> Outcome:
    def nothing(result: Result) -> Outcome:
        return {"result": result, "fills": {}}

    paper = store.paper(paper_id)
    if paper is None:
        return nothing("gone")
    if paper["status"] != "ready":
        return nothing("skipped")  # its own processing run writes the metadata
    stored = paper.get("arxiv_id")
    if stored:
        # Already known (a demo paper's comes from the list), so the file need not be read.
        arxiv_id, values = str(stored), {}
    else:
        data = store.download(str(paper["storage_path"]))
        # A file that grew since it was approved is not the file that was processed (open item 13).
        if data is None or len(data) > int(paper["file_size_bytes"]):
            return nothing("skipped")
        document = parser.parse(data, check_pdf(data), lambda _fraction: None)
        found = find_arxiv_id(document.blocks)
        if found is None:
            return nothing("no_arxiv_id")
        arxiv_id = found
        # The ID is printed on the paper, so it needs no answer from arXiv.
        values = _values(paper, {"arxiv_id": arxiv_id}, "pdf")
    if not all(paper.get(name) for name in ("title", "authors", "year")):
        record = arxiv.lookup(arxiv_id)
        if record is None:
            if not values:
                return nothing("no_answer")
        else:
            found = {
                "title": record.title,
                "authors": [author_row(a) for a in record.authors],
                "year": record.year,
            }
            more = _values({**paper, **values}, found, "arxiv")
            values = {**values, **more}
    if not values:
        return nothing("nothing_to_fill")
    fills = {name: value for name, value in values.items() if name != "metadata_sources"}
    if not write:
        return {"result": "would_fill", "fills": fills}
    if not store.update_paper(paper_id, values):
        return nothing("gone")
    return {"result": "filled", "fills": fills}


def refresh_all(
    store: BackfillStore,
    parser: Parser,
    arxiv: ArxivLookup,
    sleep: Callable[[float], None] = time.sleep,
    *,
    write: bool = False,
) -> dict[str, Outcome]:
    """Every ready paper that lacks authors or a year. One bad paper never stops the rest."""
    outcomes: dict[str, Outcome] = {}
    for number, paper_id in enumerate(store.papers_missing_metadata()):
        if number:
            sleep(ARXIV_PAUSE_S)
        try:
            outcome = refresh_one(store, parser, arxiv, paper_id, write=write)
        except Exception as error:
            # The type only: a fault's text may quote the paper.
            log.warning("metadata for paper %s failed: %s", paper_id, type(error).__name__)
            outcome: Outcome = {"result": "error", "fills": {}}
        outcomes[paper_id] = outcome
        fields = ", ".join(sorted(outcome["fills"])) or "none"
        log.info("metadata for paper %s: %s (fields: %s)", paper_id, outcome["result"], fields)
    return outcomes

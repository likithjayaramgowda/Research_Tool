"""Filling authors and year after the fact, against a pretend Supabase."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

import pytest

from fakes import PAPER, FakeParser, FakeStore
from litlens_core.document import Author, Block, Box
from litlens_worker.arxiv import ArxivRecord
from litlens_worker.backfill import ARXIV_PAUSE_S, refresh_all, refresh_one

STAMP = Block("header_footer", "arXiv:1706.03762v7 [cs.CL]", (Box(1, 0, 0, 0.05, 1),), None)
RECORD = ArxivRecord("Their Title", (Author("Doe", "Jane", "Jane Doe"),), 2017)


@dataclass
class FakeArxiv:
    record: ArxivRecord | None = RECORD
    asked: list[str] = field(default_factory=list[str])

    def lookup(self, arxiv_id: str) -> ArxivRecord | None:
        self.asked.append(arxiv_id)
        return self.record


def ready(**values: object) -> FakeStore:
    store = FakeStore()
    assert store.row is not None
    empty: dict[str, object] = {"status": "ready", "title": "Mine", "year": None}
    store.row.update(empty | {"authors": list[str](), "metadata_sources": dict[str, str]()})
    store.row.update({"arxiv_id": "1706.03762"})
    store.row.update(values)
    return store


def run(store: FakeStore, arxiv: FakeArxiv | None = None, parser: FakeParser | None = None) -> str:
    parser, arxiv = parser or FakeParser(blocks=[STAMP]), arxiv or FakeArxiv()
    return refresh_one(store, parser, arxiv, PAPER, write=True)["result"]


def test_a_dry_run_says_what_it_would_fill_and_writes_nothing() -> None:
    store = ready()
    outcome = refresh_one(store, FakeParser(blocks=[STAMP]), FakeArxiv(), PAPER)
    assert outcome == {
        "result": "would_fill",
        "fills": {
            "authors": [{"family": "Doe", "given": "Jane", "full": "Jane Doe"}],
            "year": 2017,
        },
    }
    assert store.writes == []


def test_a_paper_deleted_before_the_write_is_gone_and_reports_no_fills() -> None:
    class Vanishing(FakeStore):
        def update_paper(self, paper_id: str, values: Mapping[str, Any]) -> bool:
            return False

    store = Vanishing()
    assert store.row is not None
    store.row.update({"status": "ready"})
    outcome = refresh_one(store, FakeParser(blocks=[STAMP]), FakeArxiv(), PAPER, write=True)
    assert outcome == {"result": "gone", "fills": {}}


def test_empty_authors_and_year_are_filled_and_nothing_else_is_touched() -> None:
    store, arxiv = ready(metadata_sources={"title": "pdf"}), FakeArxiv()
    assert run(store, arxiv) == "filled"
    assert arxiv.asked == ["1706.03762"]
    assert store.writes == [
        {
            "authors": [{"family": "Doe", "given": "Jane", "full": "Jane Doe"}],
            "year": 2017,
            "metadata_sources": {"title": "pdf", "authors": "arxiv", "year": "arxiv"},
        }
    ]
    assert "replace" not in store.log  # no chunk is rewritten


def test_a_value_the_paper_already_has_is_kept_with_its_source() -> None:
    store = ready(year=2016, metadata_sources={"year": "pdf"})
    assert run(store) == "filled"
    (written,) = store.writes
    assert "year" not in written and "title" not in written
    assert written["metadata_sources"] == {"year": "pdf", "authors": "arxiv"}


def test_a_missing_title_comes_from_arxiv_too() -> None:
    store = ready(title=None)
    run(store)
    assert store.writes[0]["title"] == "Their Title"


def test_nothing_is_written_when_arxiv_adds_nothing() -> None:
    store = ready(year=2017)
    assert run(store, FakeArxiv(ArxivRecord("T", (), 2017))) == "nothing_to_fill"
    assert store.writes == []


@pytest.mark.parametrize(
    ("stored", "parser", "arxiv", "result"),
    [
        (None, FakeParser(blocks=[]), FakeArxiv(), "no_arxiv_id"),
        ("1706.03762", FakeParser(blocks=[]), FakeArxiv(None), "no_answer"),
    ],
)
def test_no_id_or_no_answer_writes_nothing(
    stored: str | None, parser: FakeParser, arxiv: FakeArxiv, result: str
) -> None:
    store = ready(arxiv_id=stored)
    assert run(store, arxiv, parser) == result
    assert store.writes == []


@pytest.mark.parametrize("status", ["uploaded", "parsing", "failed"])
def test_only_ready_papers_are_looked_at(status: str) -> None:
    store = ready(status=status)
    assert run(store) == "skipped"
    assert "download" not in store.log


def test_a_missing_or_grown_file_is_left_alone() -> None:
    missing = ready(arxiv_id=None)
    missing.data = None
    assert run(missing) == "skipped"
    grown = ready(arxiv_id=None, file_size_bytes=1)
    assert run(grown) == "skipped"
    assert missing.writes == grown.writes == []


def test_a_deleted_paper_is_gone() -> None:
    store = ready()
    store.delete()
    assert run(store) == "gone"


@pytest.mark.parametrize(("write", "result"), [(False, "would_fill"), (True, "filled")])
def test_one_bad_paper_does_not_stop_the_rest_and_arxiv_is_not_hurried(
    write: bool, result: str, caplog: pytest.LogCaptureFixture
) -> None:
    class Two(FakeStore):
        def papers_missing_metadata(self) -> list[str]:
            return ["bad", PAPER]

        def paper(self, paper_id: str) -> dict[str, object] | None:
            if paper_id == "bad":
                raise RuntimeError("text from a paper")
            return super().paper(paper_id)

    store = Two()
    assert store.row is not None
    store.row.update({"status": "ready"})
    pauses: list[float] = []
    with caplog.at_level("INFO", logger="litlens.worker"):
        results = refresh_all(
            store, FakeParser(blocks=[STAMP]), FakeArxiv(), pauses.append, write=write
        )
    assert {paper: o["result"] for paper, o in results.items()} == {"bad": "error", PAPER: result}
    assert pauses == [ARXIV_PAUSE_S]
    assert bool(store.writes) is write
    # The log names fields, never their values or a fault's text.
    assert "authors" in caplog.text
    assert "Doe" not in caplog.text and "text from a paper" not in caplog.text


def test_a_paper_missing_only_its_arxiv_id_gets_it_without_asking_arxiv() -> None:
    arxiv = FakeArxiv()
    store = ready(arxiv_id=None, year=2017, authors=[{"family": "Doe"}])
    assert run(store, arxiv) == "filled"
    assert arxiv.asked == []
    assert store.writes == [{"arxiv_id": "1706.03762", "metadata_sources": {"arxiv_id": "pdf"}}]


def test_the_printed_id_is_filled_even_when_arxiv_does_not_answer() -> None:
    store = ready(arxiv_id=None)
    assert run(store, FakeArxiv(None)) == "filled"
    assert store.writes == [{"arxiv_id": "1706.03762", "metadata_sources": {"arxiv_id": "pdf"}}]


def test_the_id_and_what_arxiv_says_are_written_together_each_with_its_source() -> None:
    store = ready(arxiv_id=None)
    assert run(store) == "filled"
    (written,) = store.writes
    assert written["arxiv_id"] == "1706.03762" and written["year"] == 2017
    assert written["metadata_sources"] == {"arxiv_id": "pdf", "authors": "arxiv", "year": "arxiv"}


def test_a_paper_that_already_has_its_id_is_not_read_and_arxiv_is_asked_about_that_id() -> None:
    # A demo paper's ID comes from the list, and its PDF may not print one at all.
    arxiv = FakeArxiv()
    store = ready(arxiv_id="2211.10487")
    parser = FakeParser(blocks=[])  # a file that prints no ID
    assert run(store, arxiv, parser) == "filled"
    assert arxiv.asked == ["2211.10487"]
    assert "download" not in store.log
    (written,) = store.writes
    assert written["year"] == 2017 and "arxiv_id" not in written
    assert written["metadata_sources"] == {"authors": "arxiv", "year": "arxiv"}

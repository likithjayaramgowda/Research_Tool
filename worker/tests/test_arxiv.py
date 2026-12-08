"""arXiv's lookup: finding the ID, reading the answer, and never failing a paper."""

import logging
from typing import Any

import pytest

from fakes import PAPER, FakeParser, FakeStore, pipeline
from litlens_core.document import Author, Block, Box, Metadata
from litlens_worker.arxiv import ArxivClient, ArxivRecord, find_arxiv_id, parse_feed
from litlens_worker.pipeline import metadata_values

FEED = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>http://arxiv.org/abs/2309.15217v2</id>
    <published>2023-09-26T17:00:00Z</published>
    <title>Ragas:
  Automated Evaluation of Retrieval Augmented Generation</title>
    <author><name>Shahul Es</name></author>
    <author><name>Jithin James</name></author>
    <author><name>Plato</name></author>
  </entry>
</feed>"""
ERROR_FEED = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
<id>http://arxiv.org/api/errors#incorrect_id_format</id><title>Error</title></entry></feed>"""


def block(text: str, page: int = 1, kind: str = "header_footer") -> Block:
    return Block(kind, text, (Box(page, 0, 0, 1, 1),), None)  # type: ignore[arg-type]


# ── finding the ID ──────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("arXiv:2309.15217v2 [cs.CL] 26 Sep 2023", "2309.15217"),
        ("arXiv:2309.15217 [cs.CL]", "2309.15217"),
        ("arXiv:0704.0001v1", "0704.0001"),
        ("arXiv:hep-th/9901001v1 5 Jan 1999", "hep-th/9901001"),
        ("arXiv:math.GT/0309136v2", "math.GT/0309136"),
        ("DOI 10.1000/2309.15217", None),
        ("no stamp here", None),
    ],
)
def test_the_id_is_read_from_the_stamp(text: str, expected: str | None) -> None:
    assert find_arxiv_id([block(text)]) == expected


def test_only_page_one_and_only_one_id_count() -> None:
    assert find_arxiv_id([block("arXiv:2309.15217v2", page=2)]) is None
    assert find_arxiv_id([block("arXiv:2309.15217v2"), block("arXiv:2309.15217v1")]) == "2309.15217"
    # A first page that cites another paper does not say which is its own.
    assert (
        find_arxiv_id([block("arXiv:2309.15217v2"), block("see arXiv:2201.00001", kind="body")])
        is None
    )
    assert find_arxiv_id([Block("body", "arXiv:2309.15217", (), None)]) is None


# ── reading the answer ──────────────────────────────────────────────────────────────────────
def test_the_feed_gives_title_authors_and_the_first_versions_year() -> None:
    record = parse_feed(FEED)
    assert record == ArxivRecord(
        "Ragas: Automated Evaluation of Retrieval Augmented Generation",
        (
            Author("Es", "Shahul", "Shahul Es"),
            Author("James", "Jithin", "Jithin James"),
            Author("Plato", "", "Plato"),
        ),
        2023,
    )


@pytest.mark.parametrize("xml", ["", "not xml", "<feed/>", ERROR_FEED, "<a><b></a>"])
def test_an_unusable_answer_is_no_answer(xml: str) -> None:
    assert parse_feed(xml) is None


# ── never failing a paper ───────────────────────────────────────────────────────────────────
def test_the_client_returns_the_record_when_arxiv_answers() -> None:
    asked: list[str] = []

    def send(arxiv_id: str) -> str:
        asked.append(arxiv_id)
        return FEED

    record = ArxivClient(send).lookup("2309.15217")
    assert record is not None and record.year == 2023 and asked == ["2309.15217"]


@pytest.mark.parametrize(
    "error", [TimeoutError("slow"), ConnectionError("down"), ValueError("secret-detail")]
)
def test_arxiv_down_or_slow_is_no_answer_and_says_only_the_error_type(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    def send(arxiv_id: str) -> str:
        raise error

    with caplog.at_level(logging.INFO, logger="litlens.worker"):
        assert ArxivClient(send).lookup("2309.15217") is None
    assert type(error).__name__ in caplog.text and str(error) not in caplog.text


def test_the_real_request_has_a_short_timeout_and_no_user_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    class Response:
        text = FEED

        def raise_for_status(self) -> None:
            pass

    def get(url: str, **kwargs: Any) -> Response:
        seen.update(url=url, **kwargs)
        return Response()

    monkeypatch.setattr("litlens_worker.arxiv.httpx2.get", get)
    assert ArxivClient().lookup("2309.15217") is not None
    assert seen["url"].startswith("https://export.arxiv.org/")
    assert seen["params"] == {"id_list": "2309.15217", "max_results": "1"}
    assert seen["timeout"].read == 15.0 and seen["timeout"].connect == 15.0
    assert set(seen["headers"]) == {"User-Agent"} and "@" not in seen["headers"]["User-Agent"]


# ── which source wins ───────────────────────────────────────────────────────────────────────
PDF = Metadata(
    title="Printed Title",
    authors=(Author("Pdf", "Writer"),),
    year=2020,
    journal="J. Printed",
    doi="10.1/x",
)
ARXIV = ArxivRecord("Official Title", (Author("Es", "Shahul", "Shahul Es"),), 2023)


def doc(metadata: Metadata) -> Any:
    return FakeParser(metadata=metadata).parse(b"", 1, lambda _: None)


def test_arxiv_wins_authors_and_year_the_pdf_wins_the_title_and_the_rest() -> None:
    values = metadata_values(doc(PDF), None, ARXIV)
    assert (
        values["authors"] == [{"family": "Es", "given": "Shahul", "full": "Shahul Es"}]
        and values["year"] == 2023
    )
    assert values["title"] == "Printed Title" and values["doi"] == "10.1/x"
    assert values["journal"] == "J. Printed"
    assert values["metadata_sources"] == {
        "title": "pdf", "authors": "arxiv", "year": "arxiv", "journal": "pdf", "doi": "pdf",
    }  # fmt: skip


def test_arxiv_gives_the_title_only_when_the_pdf_had_none() -> None:
    values = metadata_values(doc(Metadata()), None, ARXIV)
    assert values["title"] == "Official Title"
    assert values["metadata_sources"] == {"title": "arxiv", "authors": "arxiv", "year": "arxiv"}


def test_a_title_the_student_has_is_never_replaced() -> None:
    values = metadata_values(doc(PDF), "My own name", ARXIV)
    assert "title" not in values and "title" not in values["metadata_sources"]


def test_with_no_arxiv_answer_the_pdf_fills_what_it_can_and_the_rest_stays_empty() -> None:
    values = metadata_values(doc(Metadata(title="T")), None, None)
    assert values == {"title": "T", "metadata_sources": {"title": "pdf"}}
    assert metadata_values(doc(Metadata()), None, None) == {}


def test_a_later_run_keeps_where_the_kept_values_came_from() -> None:
    values = metadata_values(doc(Metadata()), None, None, {"authors": "arxiv", "year": "arxiv"})
    assert values == {"metadata_sources": {"authors": "arxiv", "year": "arxiv"}}


# ── in the pipeline ─────────────────────────────────────────────────────────────────────────
class Lookup:
    def __init__(self, record: ArxivRecord | None = None, error: Exception | None = None) -> None:
        self.record, self.error = record, error
        self.asked: list[str] = []

    def lookup(self, arxiv_id: str) -> ArxivRecord | None:
        self.asked.append(arxiv_id)
        if self.error:
            raise self.error
        return self.record


STAMPED = FakeParser(
    metadata=Metadata(title="Printed Title"),
    blocks=(
        block("arXiv:2309.15217v2 [cs.CL] 26 Sep 2023"),
        block("Something was studied.", kind="body"),
    ),
)


def test_a_paper_with_an_id_gets_arxivs_authors_and_year_and_the_sources_are_stored() -> None:
    store, lookup = FakeStore(), Lookup(ARXIV)
    p = pipeline(store, STAMPED)
    p.arxiv = lookup
    outcome = p.process(PAPER)
    assert outcome.result == "ready" and lookup.asked == ["2309.15217"]
    assert store.row is not None
    assert store.row["year"] == 2023 and store.row["authors"][0]["family"] == "Es"
    assert store.row["metadata_sources"]["authors"] == "arxiv"
    assert outcome.stats["arxiv_id_found"] and outcome.stats["arxiv_answered"]


def test_a_paper_with_no_id_never_asks_arxiv() -> None:
    store, lookup = FakeStore(), Lookup(ARXIV)
    p = pipeline(store, FakeParser(metadata=Metadata(title="T", year=2019)))
    p.arxiv = lookup
    outcome = p.process(PAPER)
    assert lookup.asked == [] and outcome.result == "ready"
    assert store.row is not None and store.row["year"] == 2019
    assert store.row["metadata_sources"] == {"title": "pdf", "year": "pdf"}


def test_arxiv_with_no_answer_does_not_fail_the_paper() -> None:
    store = FakeStore()
    p = pipeline(store, STAMPED)
    p.arxiv = Lookup(None)
    outcome = p.process(PAPER)
    assert outcome.result == "ready" and outcome.stats["arxiv_answered"] is False
    assert store.row is not None and "year" not in store.row
    # The printed ID is kept even when arXiv says nothing: it is what the paper shows.
    assert store.row["metadata_sources"] == {"title": "pdf", "arxiv_id": "pdf"}
    assert store.row["arxiv_id"]


def test_a_real_client_whose_network_is_down_does_not_fail_the_paper() -> None:
    def down(arxiv_id: str) -> str:
        raise TimeoutError

    store = FakeStore()
    p = pipeline(store, STAMPED)
    p.arxiv = ArxivClient(down)
    assert p.process(PAPER).result == "ready"
    assert store.row is not None and store.row["status"] == "ready"


def test_a_multi_word_family_name_is_kept_whole_beside_the_guess() -> None:
    feed = FEED.replace("<name>Plato</name>", "<name>Pieter van  der Berg</name>")
    record = parse_feed(feed)
    assert record is not None
    last = record.authors[-1]
    assert (last.family, last.given, last.full) == ("Berg", "Pieter van der", "Pieter van der Berg")


def test_a_pdf_author_has_no_full_name_to_store() -> None:
    values = metadata_values(doc(PDF), None, None)
    assert values["authors"] == [{"family": "Pdf", "given": "Writer"}]


def test_only_ascii_digits_make_an_arxiv_id() -> None:
    # The database refuses other digits, which would stop the paper from becoming ready.
    stamp = Block("body", "arXiv:\u0662\u0663\u0660\u0669.15217", (Box(1, 0, 0, 1, 1),), None)
    assert find_arxiv_id([stamp]) is None

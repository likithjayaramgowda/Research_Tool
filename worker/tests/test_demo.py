"""The demo library's writer, without Supabase or Modal."""

import hashlib
import json
from pathlib import Path
from typing import Any

import httpx2
import pytest

import pdfs
from fakes import PAPER, FakeEmbedder, FakeParser, FakeStore, pipeline
from litlens_core.document import Author
from litlens_worker.arxiv import ArxivRecord
from litlens_worker.demo import (
    DEMO_COLLECTION_ID,
    DemoAnswer,
    DemoPaper,
    DemoRefusedError,
    DemoStore,
    add_paper,
    paper_id,
    publish,
    search,
    topic_of,
)
from litlens_worker.store import Row, StoreError

DATA = pdfs.normal()
ENTRY: DemoPaper = {
    "arxiv_id": "2309.15217",
    "version": "v2",
    "title": "Ragas",
    "licence_url": "http://creativecommons.org/licenses/by/4.0/",
    "sha256": hashlib.sha256(DATA).hexdigest(),
}
ROOT = Path(__file__).resolve().parents[2]


class Arxiv:
    def lookup(self, arxiv_id: str) -> ArxivRecord | None:
        return ArxivRecord("Ragas", (Author("Es", "Shahul"),), 2023)


def demo_store(handle: Any) -> DemoStore:
    return DemoStore(httpx2.Client(base_url="http://x", transport=httpx2.MockTransport(handle)))


class Recorder:
    """A DemoStore transport that keeps requests; inserting a paper creates the fake row."""

    def __init__(self, store: FakeStore) -> None:
        self.store = store
        self.seen: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.seen.append(request)
        if request.url.path == "/rest/v1/papers":
            self.store.row = {**json.loads(request.content), "title": None}
        return httpx2.Response(201)


def fresh() -> FakeStore:
    store = FakeStore(data=DATA)
    store.row = None
    return store


def with_arxiv(store: FakeStore):  # noqa: ANN201
    parser = FakeParser()
    made = pipeline(store, parser)
    made.arxiv = Arxiv()
    return made, parser


def printed_id(parser: FakeParser) -> None:
    from litlens_core.document import Block, Box

    parser.blocks = (Block("body", "arXiv:2309.15217v2 [cs.CL]", (Box(1, 0, 0, 1, 1),), None),)


def test_the_id_is_the_same_every_time_and_differs_between_papers() -> None:
    assert paper_id("2309.15217") == paper_id("2309.15217") != paper_id("2311.09476")


def test_a_listed_paper_is_stored_in_the_demo_and_processed_to_ready() -> None:
    store = fresh()
    sent = Recorder(store)
    made, parser = with_arxiv(store)
    printed_id(parser)
    result = add_paper(store, demo_store(sent), made, ENTRY, DATA)
    assert result["problems"] == [] and (result["year"], result["authors"]) == (2023, 1)
    assert store.row and store.row["title"] == result["title"] == "Ragas"
    assert store.row["arxiv_id"] == "2309.15217"
    assert store.row["metadata_sources"] == {
        "title": "arxiv",
        "authors": "arxiv",
        "year": "arxiv",
        "arxiv_id": "pdf",
    }
    upload, insert = sent.seen
    found = paper_id("2309.15217")
    assert upload.url.path == f"/storage/v1/object/papers/demo/{found}.pdf"
    assert upload.content == DATA
    row = json.loads(insert.content)
    assert row["collection_id"] == DEMO_COLLECTION_ID
    assert row["original_filename"] == "2309.15217v2.pdf"
    assert (row["storage_path"], row["status"]) == (f"demo/{found}.pdf", "uploaded")
    assert store.row and store.row["status"] == "ready" and store.chunks


def test_a_file_that_is_not_the_listed_one_writes_nothing() -> None:
    store = fresh()
    sent = Recorder(store)
    with pytest.raises(DemoRefusedError):
        add_paper(store, demo_store(sent), pipeline(store), ENTRY, DATA + b" ")
    assert sent.seen == [] and store.log == []


@pytest.mark.parametrize(("again", "parses"), [(False, 0), (True, 1)])
def test_a_ready_paper_is_processed_again_only_when_asked(again: bool, parses: int) -> None:
    store = FakeStore(data=DATA)
    assert store.row
    store.row.update(
        status="ready",
        title="Ragas",
        authors=[{"family": "Es"}],
        year=2023,
        arxiv_id="2309.15217",
        metadata_sources={"authors": "arxiv", "year": "arxiv"},
    )
    sent = Recorder(store)
    made, parser = with_arxiv(store)
    result = add_paper(store, demo_store(sent), made, ENTRY, DATA, again=again)
    assert parser.calls == parses and result["problems"] == [] and sent.seen == []


def ready_demo_store(cited: bool) -> FakeStore:
    store = FakeStore(data=DATA, cited=cited)
    assert store.row
    store.row.update(
        collection_id=DEMO_COLLECTION_ID,
        storage_path="demo/ragas.pdf",
        status="ready",
        title="Ragas",
        authors=[{"family": "Es"}],
        year=2023,
        metadata_sources={"authors": "arxiv", "year": "arxiv"},
    )
    return store


def test_a_paper_with_published_answers_is_not_processed_again_even_when_asked() -> None:
    store = ready_demo_store(cited=True)
    made, parser = with_arxiv(store)
    result = add_paper(store, demo_store(Recorder(store)), made, ENTRY, DATA, again=True)
    assert result["problems"] == ["not processed again: published answers cite it"]
    assert parser.calls == 0 and "replace" not in store.log and "download" not in store.log
    # The ID from the list is still filled in: that touches no passage.
    (written,) = store.writes
    assert written["arxiv_id"] == "2309.15217" and "status" not in written
    assert written["metadata_sources"]["arxiv_id"] == "arxiv"


@pytest.mark.parametrize("status", ["ready", "uploaded", "failed"])
def test_the_pipeline_itself_refuses_so_a_queued_job_cannot_either(status: str) -> None:
    store = ready_demo_store(cited=True)
    assert store.row
    store.row["status"] = status
    outcome = pipeline(store).process(PAPER)
    assert (outcome.result, outcome.cited_by_demo) == ("skipped", True)
    assert store.writes == [] and "replace" not in store.log


def test_a_demo_paper_no_answer_cites_is_processed() -> None:
    store = ready_demo_store(cited=False)
    assert pipeline(store).process(PAPER).result == "ready"
    assert "cited?" in store.log


def test_a_cited_paper_in_a_second_demo_topic_is_protected_too() -> None:
    store = ready_demo_store(cited=True)
    assert store.row
    store.row["collection_id"] = "00000000-0000-0000-0000-000000000002"
    assert pipeline(store).process(PAPER).cited_by_demo is True


def test_a_students_paper_is_never_asked_about_demo_answers() -> None:
    store = FakeStore(data=DATA, cited=True)
    assert pipeline(store).process(PAPER).result == "ready"
    assert "cited?" not in store.log


def test_ready_without_arxiv_authors_and_year_is_reported() -> None:
    store = fresh()
    result = add_paper(store, demo_store(Recorder(store)), pipeline(store), ENTRY, DATA)
    assert result["problems"] == ["authors is not from arXiv", "year is not from arXiv"]


def test_a_refused_paper_reports_its_status() -> None:
    data = b"not a pdf"
    entry: DemoPaper = {**ENTRY, "sha256": hashlib.sha256(data).hexdigest()}
    store = fresh()
    store.data = data
    result = add_paper(store, demo_store(Recorder(store)), pipeline(store), entry, data)
    assert "status is failed" in result["problems"]
    assert store.row and not store.row.get("title")  # only a ready paper gets the title


def test_search_asks_for_the_demo_only_and_returns_the_passages() -> None:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if "rpc" in request.url.path:
            return httpx2.Response(200, json=[{"chunk_id": "c1", "meaning_similarity": 0.9}])
        return httpx2.Response(200, json=[{"id": "c1"}])

    (found,) = search(
        demo_store(handle), FakeEmbedder(), ["Why?"], match_count=10, candidates=20, rrf_k=60
    )
    assert found["chunks"] == [{"id": "c1"}] and found["hits"][0]["chunk_id"] == "c1"
    asked = json.loads(seen[0].content)
    assert asked["collection"] == DEMO_COLLECTION_ID
    assert (asked["match_count"], asked["candidates"], asked["rrf_k"]) == (10, 20, 60)
    assert seen[1].url.params["id"] == "in.(c1)"


def test_a_search_with_no_hits_reads_no_passages() -> None:
    seen: list[str] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.path)
        return httpx2.Response(200, json=[])

    (found,) = search(
        demo_store(handle), FakeEmbedder(), ["Why?"], match_count=1, candidates=1, rrf_k=60
    )
    assert found["chunks"] == [] and seen == ["/rest/v1/rpc/hybrid_search"]


def answer(question: str = "Why?", citations: list[str] | None = None) -> DemoAnswer:
    cited = ["c1"] if citations is None else citations
    return {
        "question": question,
        "answer": [{"id": "s1", "text": "Because.", "citations": cited}],
        "model": "m",
        "prompt_version": "answer@4",
        "created_at": "2026-12-08T12:00:00+00:00",
    }


def passage(collection: str = DEMO_COLLECTION_ID, status: str = "ready") -> Row:
    return {"id": "c1", "papers": {"collection_id": collection, "status": status}}


def publisher(rows: list[Row]) -> tuple[DemoStore, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.method == "GET":
            return httpx2.Response(200, json=rows)
        return httpx2.Response(204)

    return demo_store(handle), seen


def test_publishing_replaces_the_answers_in_order() -> None:
    demo, seen = publisher([passage()])
    assert publish(demo, [answer("One?"), answer("Two?")]) == 2
    # One write: the function that replaces the whole set in one transaction.
    assert [r.method for r in seen] == ["GET", "POST"]
    assert seen[1].url.path == "/rest/v1/rpc/replace_demo_answers"
    rows = json.loads(seen[1].content)["new_answers"]
    assert [(r["position"], r["question"]) for r in rows] == [(1, "One?"), (2, "Two?")]
    assert rows[0]["model"] == "m" and rows[0]["created_at"].startswith("2026-12-08")


def test_publishing_nothing_removes_the_answers() -> None:
    demo, seen = publisher([])
    assert publish(demo, []) == 0
    (call,) = seen
    assert call.url.path == "/rest/v1/rpc/replace_demo_answers"
    assert json.loads(call.content) == {"new_answers": [], "topic": DEMO_COLLECTION_ID}


@pytest.mark.parametrize(
    "rows",
    [[], [passage(collection="someone-elses")], [passage(status="parsing")]],
)
def test_a_citation_outside_the_ready_demo_publishes_nothing(rows: list[Row]) -> None:
    demo, seen = publisher(rows)
    with pytest.raises(DemoRefusedError):
        publish(demo, [answer()])
    assert [r.method for r in seen] == ["GET"]


@pytest.mark.parametrize(
    "bad",
    [
        [answer(citations=[])],
        [answer(question=" padded ")],
        [answer(question="")],
        [answer(question="x" * 501)],
        [{**answer(), "answer": []}],
        [{**answer(), "model": ""}],
        [{**answer(), "answer": [{"id": "s1", "text": " ", "citations": ["c1"]}]}],
        [answer(), answer()],
    ],
)
def test_a_bad_answer_publishes_nothing(bad: list[DemoAnswer]) -> None:
    demo, seen = publisher([passage()])
    with pytest.raises(DemoRefusedError):
        publish(demo, bad)
    assert seen == []


def test_a_failed_write_is_an_error() -> None:

    def broken(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500)

    demo = demo_store(broken)
    with pytest.raises(StoreError):
        demo.replace_answers([], DEMO_COLLECTION_ID)
    with pytest.raises(StoreError):
        demo.upload("demo/x.pdf", b"x")


def test_every_listed_paper_is_cc_by_and_listed_once() -> None:
    listed = json.loads((ROOT / "apps/web/src/lib/demo/papers.json").read_text())
    assert {p["licence_url"] for p in listed} == {"http://creativecommons.org/licenses/by/4.0/"}
    assert len({p["arxiv_id"] for p in listed}) == len(listed)
    assert all(len(p["sha256"]) == 64 for p in listed)


# ── several demo topics (D40) ───────────────────────────────────────────────────────────────
OTHER_TOPIC = "00000000-0000-0000-0000-0000000000e1"


def test_a_topic_is_found_by_its_slug_and_must_be_a_demo() -> None:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        found = request.url.params["slug"] == "eq.exoplanets"
        return httpx2.Response(200, json=[{"id": OTHER_TOPIC}] if found else [])

    demo = demo_store(handle)
    assert demo.topic_id("exoplanets") == OTHER_TOPIC
    assert seen[0].url.params["is_demo"] == "is.true"  # a student's topic is never a target
    with pytest.raises(DemoRefusedError, match="no demo topic called 'nope'"):
        demo.topic_id("nope")


def test_a_listed_paper_names_its_topic_and_the_first_is_the_default() -> None:
    assert topic_of(ENTRY) == "rag"
    assert topic_of({**ENTRY, "topic": "exoplanets"}) == "exoplanets"


def test_a_paper_is_stored_in_the_topic_it_was_given() -> None:
    store = fresh()
    sent = Recorder(store)
    made, _ = with_arxiv(store)
    add_paper(store, demo_store(sent), made, ENTRY, DATA, collection=OTHER_TOPIC)
    assert json.loads(sent.seen[1].content)["collection_id"] == OTHER_TOPIC


def test_search_looks_only_in_the_topic_given_and_says_which() -> None:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return httpx2.Response(200, json=[])

    (found,) = search(
        demo_store(handle),
        FakeEmbedder(),
        ["Why?"],
        collection=OTHER_TOPIC,
        match_count=1,
        candidates=1,
        rrf_k=60,
    )
    assert json.loads(seen[0].content)["collection"] == OTHER_TOPIC
    assert found["collection"] == OTHER_TOPIC


def test_publishing_to_a_topic_replaces_that_topics_answers_and_cites_only_its_papers() -> None:
    demo, seen = publisher([passage(collection=OTHER_TOPIC)])
    assert publish(demo, [answer()], OTHER_TOPIC) == 1
    assert json.loads(seen[1].content)["topic"] == OTHER_TOPIC
    # A passage from the first topic is refused for another topic's answer.
    demo, seen = publisher([passage(collection=DEMO_COLLECTION_ID)])
    with pytest.raises(DemoRefusedError):
        publish(demo, [answer()], OTHER_TOPIC)
    assert [r.method for r in seen] == ["GET"]


PAPER_A = {
    "id": "pa",
    "title": "A",
    "original_filename": "a.pdf",
    "status": "ready",
    "arxiv_id": "1",
}
PAPER_B = {
    "id": "pb",
    "title": "B",
    "original_filename": "b.pdf",
    "status": "ready",
    "arxiv_id": "2",
}


def mention_server(papers: list[Row]) -> tuple[DemoStore, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        if request.url.path == "/rest/v1/papers":
            return httpx2.Response(200, json=papers)
        if "rpc" in request.url.path:
            return httpx2.Response(200, json=[{"chunk_id": "c1", "paper_id": "pa"}])
        return httpx2.Response(200, json=[{"id": "c1"}])

    return demo_store(handle), seen


def test_named_papers_are_found_by_arxiv_id_in_the_order_given() -> None:
    demo, seen = mention_server([PAPER_A, PAPER_B])
    assert demo.papers_by_arxiv(OTHER_TOPIC, ["2", "1"]) == [PAPER_B, PAPER_A]
    assert seen[0].url.params["collection_id"] == f"eq.{OTHER_TOPIC}"
    assert seen[0].url.params["arxiv_id"] == "in.(2,1)"


def test_a_named_paper_that_is_not_in_the_topic_stops_the_search() -> None:
    demo, _ = mention_server([PAPER_A])
    with pytest.raises(DemoRefusedError, match="not in this topic: 2"):
        demo.papers_by_arxiv(OTHER_TOPIC, ["1", "2"])


def test_two_named_papers_split_the_places_and_each_gets_its_closest_passage() -> None:
    demo, seen = mention_server([PAPER_A, PAPER_B])
    (found,) = search(
        demo,
        FakeEmbedder(),
        ["Why?"],
        collection=OTHER_TOPIC,
        match_count=10,
        candidates=20,
        rrf_k=60,
        mentions=[["1", "2"]],
    )
    asked, nearest = (json.loads(r.content) for r in seen if "rpc" in r.url.path)
    assert (
        asked["only_papers"] == ["pa", "pb"]
        and asked["per_paper"] == 8
        and asked["match_count"] == 16
    )
    assert asked["candidates"] == 200 and asked["query_text"] == "Why?"
    assert nearest["query_text"] == "" and nearest["per_paper"] == 1
    assert nearest["match_count"] == 2 and nearest["candidates"] == 5_000
    assert found["papers"] == [PAPER_A, PAPER_B] and found["nearest"]


def test_one_named_paper_is_searched_alone_with_no_split() -> None:
    demo, seen = mention_server([PAPER_A])
    found, plain = search(
        demo,
        FakeEmbedder(),
        ["Why?", "And?"],
        match_count=10,
        candidates=20,
        rrf_k=60,
        mentions=[["1"], []],
    )
    asked = json.loads(next(r for r in seen if "rpc" in r.url.path).content)
    assert asked["only_papers"] == ["pa"] and asked["per_paper"] is None
    assert asked["candidates"] == 20
    assert found["nearest"] == [] and "papers" not in plain

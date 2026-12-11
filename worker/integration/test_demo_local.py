"""The demo writer against local Supabase: storage, processing, the search and the answers."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import cast

import pytest
from supa import Settings, sign_in_anonymously

import pdfs
from app.questions import precomputed
from app.supabase import Connection, UserSupabase
from litlens_worker.demo import (
    DemoAnswer,
    DemoPaper,
    DemoRefusedError,
    DemoStore,
    add_paper,
    publish,
    search,
)
from litlens_worker.pipeline import Pipeline
from litlens_worker.store import Row, StoreError, SupabaseStore

QUESTION = "What was measured in the demo integration test?"


@pytest.fixture
def demo(worker: tuple[SupabaseStore, Pipeline]) -> Iterator[DemoStore]:
    """A demo writer; whatever answers were there before are put back afterwards."""
    found = DemoStore(worker[0].http)
    first = found.topic_id("rag")
    before = cast(
        list[Row], found.http.get(f"/rest/v1/demo_answers?select=*&collection_id=eq.{first}").json()
    )
    yield found
    found.replace_answers(before, first)


def test_a_demo_paper_is_added_searched_answered_and_read_by_a_visitor(
    worker: tuple[SupabaseStore, Pipeline], demo: DemoStore, settings: Settings
) -> None:
    store, pipeline = worker
    data = pdfs.normal()
    entry: DemoPaper = {
        "arxiv_id": "0000.00000",
        "version": "v1",
        "title": "Test",
        "licence_url": "http://creativecommons.org/licenses/by/4.0/",
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    added = add_paper(store, demo, pipeline, entry, data, collection=demo.topic_id("rag"))
    paper = str(added["paper_id"])
    try:
        row = store.paper(paper)
        assert row and row["status"] == "ready"
        # Running it again neither adds a second paper nor gives the passages new ids.
        (first,) = search(
            demo,
            pipeline.embedder,
            [QUESTION],
            collection=demo.topic_id("rag"),
            match_count=50,
            candidates=50,
            rrf_k=60,
        )
        add_paper(store, demo, pipeline, entry, data, collection=demo.topic_id("rag"))
        mine = [c for c in first["chunks"] if c["paper_id"] == paper]
        assert mine and demo.chunks([mine[0]["id"]])

        answer: DemoAnswer = {
            "question": QUESTION,
            "answer": [{"id": "s1", "text": "It was measured.", "citations": [mine[0]["id"]]}],
            "model": "test-model",
            "prompt_version": "answer@4",
            "created_at": "2026-12-08T12:00:00+00:00",
        }
        assert publish(demo, [answer], demo.topic_id("rag")) == 1

        # A set the database refuses leaves the published one exactly as it was.
        published = demo.http.get("/rest/v1/demo_answers?select=*").json()
        with pytest.raises(StoreError):
            demo.replace_answers(
                [{"position": 1, **answer}, {"position": 1, **answer, "question": "Another?"}],
                demo.topic_id("rag"),
            )
        assert demo.http.get("/rest/v1/demo_answers?select=*").json() == published

        # With an answer citing it, the paper cannot be processed again by any route.
        assert store.has_published_answers(paper)
        kept = demo.chunks([mine[0]["id"]])
        refused = add_paper(
            store, demo, pipeline, entry, data, again=True, collection=demo.topic_id("rag")
        )
        assert refused["problems"][0] == "not processed again: published answers cite it"
        assert pipeline.process(paper).cited_by_demo
        assert demo.chunks([mine[0]["id"]]) == kept

        connection = Connection(settings.url)
        token = sign_in_anonymously(settings)
        as_visitor = UserSupabase(settings.url, settings.anon_key, token, connection.send)
        shown = precomputed(as_visitor, QUESTION, demo.topic_id("rag"))
        assert shown and shown["precomputed"] and shown["not_covered"] is None
        assert shown["sources"][0]["chunk_id"] == mine[0]["id"]
        connection.close()
    finally:
        publish(demo, [], demo.topic_id("rag"))
        assert not store.has_published_answers(paper)
        store.http.delete("/rest/v1/papers", params={"id": f"eq.{paper}"}).raise_for_status()
        store.remove_file(f"demo/{paper}.pdf")


def set_published(store: SupabaseStore, topic: str, published: bool) -> None:
    store.http.patch(
        "/rest/v1/collections", params={"id": f"eq.{topic}"}, json={"published": published}
    ).raise_for_status()


def test_a_paper_in_a_second_topic_is_searched_and_answered_there_and_nowhere_else(
    worker: tuple[SupabaseStore, Pipeline], demo: DemoStore, settings: Settings
) -> None:
    """D40 end to end on local Supabase: add to one topic, search it, publish to it, read it."""
    store, pipeline = worker
    first, second = demo.topic_id("rag"), demo.topic_id("exoplanets")
    assert first != second
    data = pdfs.normal()
    entry: DemoPaper = {
        "arxiv_id": "0000.00002",
        "version": "v1",
        "title": "Second topic test",
        "licence_url": "http://creativecommons.org/licenses/by/4.0/",
        "sha256": hashlib.sha256(data).hexdigest(),
        "topic": "exoplanets",
    }
    added = add_paper(store, demo, pipeline, entry, data, collection=second)
    paper = str(added["paper_id"])
    try:
        stored = store.paper(paper)
        assert stored and stored["status"] == "ready" and stored["collection_id"] == second
        sizes = {"match_count": 50, "candidates": 50, "rrf_k": 60}
        (here,) = search(demo, pipeline.embedder, [QUESTION], collection=second, **sizes)  # type: ignore[arg-type]
        (there,) = search(demo, pipeline.embedder, [QUESTION], collection=first, **sizes)  # type: ignore[arg-type]
        mine = [c for c in here["chunks"] if c["paper_id"] == paper]
        assert mine and here["collection"] == second
        assert [c for c in there["chunks"] if c["paper_id"] == paper] == []

        answer: DemoAnswer = {
            "question": QUESTION,
            "answer": [{"id": "s1", "text": "It was measured.", "citations": [mine[0]["id"]]}],
            "model": "test-model",
            "prompt_version": "answer@4",
            "created_at": "2026-12-08T12:00:00+00:00",
        }
        # Cited from the first topic, the passage is refused: it is not in that topic.
        with pytest.raises(DemoRefusedError):
            publish(demo, [answer], first)
        assert publish(demo, [answer], second) == 1

        connection = Connection(settings.url)
        as_visitor = UserSupabase(
            settings.url, settings.anon_key, sign_in_anonymously(settings), connection.send
        )
        # Not published yet: a visitor cannot read its passages, so there is nothing to show.
        assert precomputed(as_visitor, QUESTION, second) is None
        set_published(store, second, True)
        shown = precomputed(as_visitor, QUESTION, second)
        assert shown and shown["precomputed"]
        # The same words asked of the first topic find no prepared answer.
        assert precomputed(as_visitor, QUESTION, first) is None
        connection.close()
    finally:
        set_published(store, second, False)
        publish(demo, [], second)
        store.http.delete("/rest/v1/papers", params={"id": f"eq.{paper}"}).raise_for_status()
        store.remove_file(f"demo/{paper}.pdf")

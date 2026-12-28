import json
from typing import Any

import httpx2
import pytest

from litlens_worker.store import Job, StoreError, SupabaseStore, client

PAPER = "33333333-3333-3333-3333-333333333333"


def store(*replies: httpx2.Response) -> tuple[SupabaseStore, list[httpx2.Request]]:
    seen: list[httpx2.Request] = []
    queue = list(replies)

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return queue.pop(0)

    return SupabaseStore(
        httpx2.Client(base_url="http://x", transport=httpx2.MockTransport(handle))
    ), seen


def body(request: httpx2.Request) -> Any:
    return json.loads(request.content)


def test_the_client_sends_the_key_as_supabase_expects_it() -> None:
    made = client("http://x/", "the-key")
    assert (made.headers["apikey"], made.headers["Authorization"]) == ("the-key", "Bearer the-key")
    made.close()


def test_one_paper_by_id() -> None:
    one, seen = store(httpx2.Response(200, json=[{"id": PAPER}]), httpx2.Response(200, json=[]))
    assert one.paper(PAPER) == {"id": PAPER}
    assert one.paper(PAPER) is None
    assert seen[0].url.params["id"] == f"eq.{PAPER}"
    # Without the collection, the demo reprocessing guard would never fire.
    assert {"collection_id", "arxiv_id"} <= set(seen[0].url.params["select"].split(","))


@pytest.mark.parametrize(("rows", "found"), [([{"id": PAPER}], True), ([], False)])
def test_an_update_says_whether_the_paper_was_there(rows: list[object], found: bool) -> None:
    one, seen = store(httpx2.Response(200, json=rows))
    assert one.update_paper(PAPER, {"progress": 5}) is found
    assert seen[0].url.params["id"] == f"eq.{PAPER}" and body(seen[0]) == {"progress": 5}


@pytest.mark.parametrize("answer", [True, False])
def test_replacing_chunks(answer: bool) -> None:
    one, seen = store(httpx2.Response(200, json=answer))
    assert one.replace_chunks(PAPER, [{"ordinal": 0}]) is answer
    assert body(seen[0]) == {"paper": PAPER, "new_chunks": [{"ordinal": 0}]}


def test_a_download_and_a_missing_file() -> None:
    missing = httpx2.Response(400, json={"statusCode": "404", "error": "not_found"})
    one, _ = store(httpx2.Response(200, content=b"pdf"), missing, httpx2.Response(500))
    assert one.download("u/p.pdf") == b"pdf"
    assert one.download("u/p.pdf") is None
    with pytest.raises(StoreError):
        one.download("u/p.pdf")


def test_removing_a_file() -> None:
    one, seen = store(httpx2.Response(200, json=[]))
    one.remove_file("u/p.pdf")
    assert seen[0].method == "DELETE" and body(seen[0]) == {"prefixes": ["u/p.pdf"]}


def test_the_queue_calls() -> None:
    row = {"msg_id": 3, "read_count": 2, "paper_id": PAPER}
    one, seen = store(
        httpx2.Response(200, json=[row]),
        httpx2.Response(200, json=[]),
        httpx2.Response(200, json=True),
        httpx2.Response(204),
        httpx2.Response(200, json=4),
    )
    assert one.read(60) == Job(3, 2, PAPER)
    assert one.read(60, PAPER) is None
    one.done(3)
    one.retry(3, 30)
    assert one.waiting() == 4
    assert body(seen[0]) == {"visibility_seconds": 60}
    assert body(seen[1]) == {"visibility_seconds": 60, "only_paper": PAPER}
    assert [r.url.path.rsplit("/", 1)[1] for r in seen[2:]] == [
        "parse_jobs_done",
        "parse_jobs_retry",
        "parse_jobs_waiting",
    ]


def test_a_failure_carries_the_status_and_nothing_from_the_body() -> None:
    one, _ = store(httpx2.Response(500, json={"message": "secret detail"}))
    with pytest.raises(StoreError) as error:
        one.paper(PAPER)
    assert "500" in str(error.value) and "secret detail" not in str(error.value)


def cited(*ids: str) -> list[dict[str, object]]:
    return [{"answer": [{"id": "s1", "text": "t", "citations": list(ids)}]}, {"answer": []}]


@pytest.mark.parametrize(("rows", "found"), [([{"id": "c1"}], True), ([], False)])
def test_whether_published_answers_cite_this_paper(rows: list[object], found: bool) -> None:
    one, seen = store(
        httpx2.Response(200, json=cited("c2", "c1", "c2")), httpx2.Response(200, json=rows)
    )
    assert one.has_published_answers(PAPER) is found
    assert seen[1].url.params["paper_id"] == f"eq.{PAPER}"
    assert seen[1].url.params["id"] == "in.(c1,c2)"


def test_with_nothing_published_no_passage_is_read() -> None:
    one, seen = store(httpx2.Response(200, json=cited()))
    assert one.has_published_answers(PAPER) is False
    assert len(seen) == 1


def test_not_knowing_what_is_published_is_an_error_not_a_no() -> None:
    one, _ = store(httpx2.Response(500))
    with pytest.raises(StoreError):
        one.has_published_answers(PAPER)


def test_papers_without_an_arxiv_id_are_looked_at_again() -> None:
    one, seen = store(httpx2.Response(200, json=[{"id": PAPER}]))
    assert one.papers_missing_metadata() == [PAPER]
    assert "arxiv_id.is.null" in seen[0].url.params["or"]


def test_the_cited_passages_are_the_ids_in_every_published_answer() -> None:
    one, _ = store(httpx2.Response(200, json=cited("c2", "c1", "c2")))
    assert one.cited_chunk_ids() == {"c1", "c2"}


def test_papers_with_old_chunks_are_asked_for_by_version_and_collection() -> None:
    one, seen = store(httpx2.Response(200, json=[{"id": PAPER, "chunks": [{"id": "c"}]}]))
    assert one.papers_with_chunker("v0", "col") == [PAPER]
    params = seen[0].url.params
    assert params["chunks.chunker_version"] == "eq.v0" and params["collection_id"] == "eq.col"
    assert params["status"] == "eq.ready" and "!inner" in params["select"]


def test_papers_with_old_chunks_in_every_collection_when_none_is_named() -> None:
    one, seen = store(httpx2.Response(200, json=[]))
    assert one.papers_with_chunker("v0") == []
    assert "collection_id" not in seen[0].url.params


def test_a_papers_passages_at_one_version_come_in_reading_order_without_vectors() -> None:
    rows = [{"id": "c1", "ordinal": 0}]
    one, seen = store(httpx2.Response(200, json=rows))
    assert one.chunks_at(PAPER, "v0") == rows
    params = seen[0].url.params
    assert (params["paper_id"], params["chunker_version"]) == (f"eq.{PAPER}", "eq.v0")
    assert params["order"] == "ordinal" and "embedding" not in params["select"].split(",")


def test_one_passage_is_changed_by_its_id_and_a_missing_one_is_false() -> None:
    one, seen = store(httpx2.Response(200, json=[{"id": "c1"}]), httpx2.Response(200, json=[]))
    assert one.update_chunk("c1", {"header": "H"}) is True
    assert one.update_chunk("c2", {"header": "H"}) is False
    assert seen[0].method == "PATCH" and seen[0].url.params["id"] == "eq.c1"
    assert body(seen[0]) == {"header": "H"}

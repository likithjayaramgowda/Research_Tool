"""A paper's whole journey on local Supabase."""

from __future__ import annotations

import subprocess
from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import cast
from uuid import UUID

import httpx2
import pytest
from student import Student
from supa import local_db_container

import pdfs
from litlens_worker.embedder import EdgeEmbedder
from litlens_worker.jobs import MAX_ATTEMPTS, VISIBILITY_SECONDS, drain, handle
from litlens_worker.pipeline import Embedder, Outcome, Pipeline
from litlens_worker.store import Row, SupabaseStore

Worker = tuple[SupabaseStore, Pipeline]
ROOT = Path(__file__).resolve().parents[2]


def chunks_of(store: SupabaseStore, paper: str) -> list[Row]:
    """With the service key: what is really in the table, whoever may read it."""
    response = store.http.get(
        "/rest/v1/chunks", params={"paper_id": f"eq.{paper}", "select": "*", "order": "ordinal"}
    )
    response.raise_for_status()
    return cast(list[Row], response.json())


def jobs_for(paper: str) -> int:
    """How many jobs for this paper are in the queue, hidden ones included. Asked of the database
    itself: reading the queue would only ever show the visible ones."""
    query = f"select count(*) from pgmq.q_parse_jobs where message ->> 'paper_id' = '{UUID(paper)}'"
    container = local_db_container(ROOT / "supabase" / "config.toml")
    found = subprocess.run(
        ["docker", "exec", container, "psql", "-U", "postgres", "-X", "-At", "-c", query],
        capture_output=True,
        text=True,
        check=True,
    )
    return int(found.stdout)


def run(worker: Worker, paper: str) -> list[Outcome]:
    store, pipeline = worker
    return drain(store, pipeline, 300, only_paper=paper).outcomes


def test_a_normal_paper_becomes_ready_with_chunks_and_vectors(
    student: Student, worker: Worker
) -> None:
    paper = student.upload(pdfs.normal(), "Normal.pdf")
    (outcome,) = run(worker, paper)
    assert outcome.result == "ready", outcome
    row = student.paper(paper)
    assert (row["status"], row["progress"], row["page_count"], row["error"]) == (
        "ready",
        100,
        3,
        None,
    )
    chunks = chunks_of(worker[0], paper)
    assert [c["ordinal"] for c in chunks] == list(range(len(chunks))) and len(chunks) >= 3
    assert {c["chunker_version"] for c in chunks} == {"v0"}
    assert {c["embedding_model"] for c in chunks} == {"supabase/gte-small"}
    assert all(len(str(c["embedding"]).split(",")) == 384 for c in chunks)
    assert all(c["bboxes"] and c["page_start"] >= 1 for c in chunks)
    assert {c["section"] for c in chunks if c["is_reference"]} == {"References"}
    # The owner reads their own chunks through RLS.
    assert len(student.session.select("chunks", {"paper_id": paper}).rows) == len(chunks)
    assert not jobs_for(paper)


def test_a_job_run_twice_leaves_one_set_of_chunks(student: Student, worker: Worker) -> None:
    paper = student.upload(pdfs.normal(), "Twice.pdf")
    run(worker, paper)
    first = chunks_of(worker[0], paper)
    assert worker[1].process(paper).result == "ready"
    second = chunks_of(worker[0], paper)
    assert [c["text"] for c in second] == [c["text"] for c in first]
    assert {c["id"] for c in second}.isdisjoint({c["id"] for c in first})  # replaced, not added


@pytest.mark.parametrize(
    ("kind", "reason"),
    [("scanned", "no_text_layer"), ("long", "too_many_pages"), ("encrypted", "encrypted_pdf")],
)
def test_refused_papers_fail_readably_and_can_be_deleted(
    student: Student, worker: Worker, kind: str, reason: str
) -> None:
    paper = student.upload(pdfs.KINDS[kind](), f"{kind}.pdf")
    (outcome,) = run(worker, paper)
    assert (outcome.result, outcome.reason) == ("failed", reason)
    row = student.paper(paper)
    assert (row["status"], row["error"]) == ("failed", reason)
    assert chunks_of(worker[0], paper) == [] and not jobs_for(paper)
    student.delete(paper)
    assert student.session.select("papers", {"id": paper}).rows == []


class DeletesFirst:
    """The student deletes the paper while its text is being embedded."""

    def __init__(self, inner: Embedder, delete: Callable[[], None]) -> None:
        self.inner, self.delete = inner, delete

    def embed(
        self, texts: Sequence[str], on_progress: Callable[[float], None]
    ) -> tuple[str, list[list[float]]]:
        found = self.inner.embed(texts, lambda _: None)
        self.delete()
        return found


def test_a_paper_deleted_mid_run_leaves_no_chunks(student: Student, worker: Worker) -> None:
    store, pipeline = worker
    paper = student.upload(pdfs.normal(), "Deleted mid-run.pdf")
    deleting = replace(
        pipeline, embedder=DeletesFirst(pipeline.embedder, lambda: student.delete(paper))
    )
    (outcome,) = run((store, deleting), paper)
    assert outcome.result == "gone"
    assert chunks_of(store, paper) == []
    assert student.session.select("papers", {"id": paper}).rows == []
    assert not jobs_for(paper)


def test_a_deleted_papers_job_is_skipped(student: Student, worker: Worker) -> None:
    paper = student.upload(pdfs.normal(), "Deleted before.pdf")
    student.delete(paper)
    assert jobs_for(paper) == 1  # deleting a paper does not delete its job
    assert [o.result for o in run(worker, paper)] == ["gone"]
    assert chunks_of(worker[0], paper) == [] and not jobs_for(paper)


def test_chunks_cannot_be_saved_for_a_paper_that_is_gone(student: Student, worker: Worker) -> None:
    paper = student.upload(pdfs.normal(), "Gone.pdf")
    run(worker, paper)
    rows = [
        {k: v for k, v in c.items() if k not in ("id", "paper_id", "created_at")}
        for c in chunks_of(worker[0], paper)
    ]
    student.delete(paper)
    assert worker[0].replace_chunks(paper, rows) is False
    assert chunks_of(worker[0], paper) == []


def test_a_taken_job_is_hidden_from_a_second_worker(student: Student, worker: Worker) -> None:
    store, pipeline = worker
    paper = student.upload(pdfs.normal(), "Hidden.pdf")
    waiting = store.waiting()
    job = store.read(VISIBILITY_SECONDS, paper)
    assert job is not None and (job.attempt, job.paper_id) == (1, paper)
    assert store.read(VISIBILITY_SECONDS, paper) is None
    assert store.waiting() == waiting - 1
    store.retry(job.msg_id, 0)
    again = store.read(0, paper)
    assert again is not None and again.attempt == 2
    handle(store, pipeline, again)


class Broken:
    def embed(
        self, texts: Sequence[str], on_progress: Callable[[float], None]
    ) -> tuple[str, list[list[float]]]:
        raise OSError("down")


def test_three_failures_end_in_a_readable_failed(student: Student, worker: Worker) -> None:
    store, pipeline = worker
    paper = student.upload(pdfs.normal(), "Unlucky.pdf")
    broken = replace(pipeline, embedder=Broken())
    for attempt in range(1, MAX_ATTEMPTS + 1):
        job = store.read(VISIBILITY_SECONDS, paper)
        assert job is not None and job.attempt == attempt
        handle(store, broken, job)
        if attempt < MAX_ATTEMPTS:
            assert student.paper(paper)["status"] != "failed"
            store.retry(job.msg_id, 0)  # rather than wait out the real delay
    row = student.paper(paper)
    assert (row["status"], row["error"]) == ("failed", "processing_failed")
    assert chunks_of(store, paper) == [] and not jobs_for(paper)


def test_a_file_swapped_for_a_larger_one_is_refused_and_removed(
    student: Student, worker: Worker
) -> None:
    store, _ = worker
    data = pdfs.normal()
    paper = student.upload(data, "Swapped.pdf")
    path = str(student.paper(paper)["storage_path"])
    swapped = store.http.post(
        f"/storage/v1/object/papers/{path}",
        content=data + b"\n%" + b"x" * 1000,
        headers={"Content-Type": "application/pdf", "x-upsert": "true"},
    )
    assert swapped.status_code == 200
    (outcome,) = run(worker, paper)
    assert outcome.reason == "file_larger_than_declared"
    assert store.download(path) is None


@pytest.mark.parametrize("who", ["nobody", "student"])
def test_only_the_service_key_may_embed(
    who: str, student: Student, target: tuple[str, str]
) -> None:
    headers = {"apikey": student.session.anon_key}
    if who == "student":
        headers["Authorization"] = f"Bearer {student.session.access_token}"
    with httpx2.Client(base_url=target[0], headers=headers, timeout=60) as http:
        assert http.post("/functions/v1/embed", json={"input": ["hello"]}).status_code == 401


def test_the_service_key_may_embed(worker: Worker) -> None:
    embedder = worker[1].embedder
    assert isinstance(embedder, EdgeEmbedder)
    model, (one, same, other) = embedder.embed(
        ["retrieval", "retrieval", "a recipe for soup"], lambda _: None
    )
    assert model == "supabase/gte-small" and len(one) == 384 and one == same != other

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
from supa import Session, Settings, local_db_container, sign_in_anonymously

import pdfs
from litlens_core.document import Author, Block, Box, Metadata, ParsedDocument, Progress
from litlens_worker.arxiv import ArxivRecord, NoLookup
from litlens_worker.backfill import refresh_one
from litlens_worker.embedder import EdgeEmbedder
from litlens_worker.jobs import MAX_ATTEMPTS, VISIBILITY_SECONDS, drain, handle
from litlens_worker.pdfium_parser import PdfiumParser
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


def _embed(target: tuple[str, str], token: str | None, anon_key: str, payload: object) -> int:
    headers = {"apikey": anon_key}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    with httpx2.Client(base_url=target[0], headers=headers, timeout=60) as http:
        return http.post("/functions/v1/embed", json=payload).status_code


def _embeddings_used(session: Session) -> int:
    rows = session.select("usage_daily", {"user_id": session.user_id}).rows
    return sum(int(row["embeddings"]) for row in rows)


def test_a_call_with_no_token_or_only_the_public_key_is_refused(
    student: Student, target: tuple[str, str]
) -> None:
    anon_key = student.session.anon_key
    assert _embed(target, None, anon_key, {"input": ["hello"]}) == 401
    assert _embed(target, anon_key, anon_key, {"input": ["hello"]}) == 401  # the anon key itself


def test_a_forged_or_tampered_token_is_refused_and_charges_nothing(
    student: Student, target: tuple[str, str]
) -> None:
    token = str(student.session.access_token)
    before = _embeddings_used(student.session)
    flipped = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
    for bad in (flipped, "a.b.c", token.split(".")[0] + ".e30." + token.split(".")[2]):
        assert _embed(target, bad, student.session.anon_key, {"input": ["hello"]}) == 401
    assert _embeddings_used(student.session) == before


def test_a_signed_in_student_may_embed_one_question_and_is_charged_for_it(
    student: Student, target: tuple[str, str]
) -> None:
    before = _embeddings_used(student.session)
    token = str(student.session.access_token)
    with httpx2.Client(
        base_url=target[0],
        headers={"apikey": student.session.anon_key, "Authorization": f"Bearer {token}"},
        timeout=60,
    ) as http:
        answer = http.post("/functions/v1/embed", json={"input": ["What is retrieval?"]})
    assert answer.status_code == 200
    (vector,) = answer.json()["embeddings"]
    assert len(vector) == 384 and answer.json()["model"] == "supabase/gte-small"
    assert _embeddings_used(student.session) == before + 1


@pytest.mark.parametrize(
    "payload",
    [
        {"input": ["one", "two"]},  # no batches
        {"input": ["x" * 601]},  # a question, not a document
        {"input": [""]},
        {"input": []},
        {"input": "not a list"},
        {"input": [7]},
    ],
)
def test_a_user_may_not_embed_batches_or_long_texts_and_a_refusal_is_free(
    payload: object, student: Student, target: tuple[str, str]
) -> None:
    before = _embeddings_used(student.session)
    status = _embed(target, str(student.session.access_token), student.session.anon_key, payload)
    assert status == 400
    assert _embeddings_used(student.session) == before


def test_a_demo_visitor_gets_ten_embeddings_a_day_then_a_429(
    settings: Settings, target: tuple[str, str]
) -> None:
    visitor = Session(settings, sign_in_anonymously(settings))
    token = str(visitor.access_token)
    statuses = [
        _embed(target, token, settings.anon_key, {"input": [f"question {n}"]}) for n in range(11)
    ]
    assert statuses == [200] * 10 + [429]
    assert _embeddings_used(visitor) == 10
    visitor.close()


def test_the_service_key_may_embed(worker: Worker) -> None:
    embedder = worker[1].embedder
    assert isinstance(embedder, EdgeEmbedder)
    model, (one, same, other) = embedder.embed(
        ["retrieval", "retrieval", "a recipe for soup"], lambda _: None
    )
    assert model == "supabase/gte-small" and len(one) == 384 and one == same != other


def test_metadata_is_filled_afterwards_without_touching_the_chunks(
    student: Student, worker: Worker
) -> None:
    """A paper processed without the arXiv lookup, then backfilled through the real PostgREST."""
    store, pipeline = worker
    paper = student.upload(pdfs.normal(), "Backfill.pdf")
    run((store, replace(pipeline, arxiv=NoLookup())), paper)
    assert student.paper(paper)["year"] is None
    assert paper in store.papers_missing_metadata()
    before = chunks_of(store, paper)

    class Stamped(PdfiumParser):
        def parse(self, data: bytes, page_count: int, on_progress: Progress) -> ParsedDocument:
            stamp = Block("header_footer", "arXiv:1706.03762v7", (Box(1, 0, 0, 1, 1),), None)
            return ParsedDocument((stamp,), page_count, Metadata(), "stamped")

    class Known:
        def lookup(self, arxiv_id: str) -> ArxivRecord | None:
            return ArxivRecord("T", (Author("Doe", "Jane"),), 2017)

    dry = refresh_one(store, Stamped(), Known(), paper)
    assert (dry["result"], dry["fills"]["year"]) == ("would_fill", 2017)
    assert student.paper(paper)["year"] is None
    assert refresh_one(store, Stamped(), Known(), paper, write=True)["result"] == "filled"
    row = student.paper(paper)
    assert (row["year"], row["authors"]) == (2017, [{"family": "Doe", "given": "Jane"}])
    assert row["metadata_sources"]["year"] == "arxiv"
    kept = store.paper(paper)
    assert kept is not None and kept["metadata_sources"] == row["metadata_sources"]
    assert paper not in store.papers_missing_metadata()
    assert chunks_of(store, paper) == before
    # A paper still waiting has no metadata either, but its own run will write it.
    waiting = student.upload(pdfs.normal(), "Waiting.pdf")
    assert waiting not in store.papers_missing_metadata()

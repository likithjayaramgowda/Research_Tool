import itertools

import pytest

import pdfs
from fakes import PAPER, FakeEmbedder, FakeStore, pipeline
from litlens_worker.jobs import MAX_ATTEMPTS, VISIBILITY_SECONDS, drain, handle
from litlens_worker.store import Job


def job(attempt: int = 1, paper: str = PAPER) -> Job:
    return Job(7, attempt, paper)


def failing() -> FakeEmbedder:
    return FakeEmbedder(error=OSError("a message that must not be logged"))


def test_success_removes_the_job() -> None:
    store = FakeStore()
    assert handle(store, pipeline(store), job()).result == "ready"
    assert store.log[-1] == "done 7"


def test_a_refusal_removes_the_job_at_once() -> None:
    store = FakeStore(data=pdfs.scanned())
    assert handle(store, pipeline(store), job()).result == "failed"
    assert store.log[-1] == "done 7"


def test_a_deleted_papers_job_is_removed_and_nothing_else_happens() -> None:
    store = FakeStore()
    store.delete()
    assert handle(store, pipeline(store), job()).result == "gone"
    assert store.log == ["paper", "done 7"]


@pytest.mark.parametrize("attempt", range(1, MAX_ATTEMPTS))
def test_a_fault_puts_the_job_back(attempt: int, caplog: pytest.LogCaptureFixture) -> None:
    store = FakeStore()
    handle(store, pipeline(store, embedder=failing()), job(attempt))
    assert store.log[-1] == "retry 7 60"
    assert store.row is not None and store.row["status"] != "failed"
    assert "must not be logged" not in caplog.text and "OSError" in caplog.text


def test_the_third_failure_marks_the_paper_failed_and_stops() -> None:
    store = FakeStore()
    outcome = handle(store, pipeline(store, embedder=failing()), job(MAX_ATTEMPTS))
    assert outcome.reason == "processing_failed" and store.log[-1] == "done 7"
    assert store.row is not None
    assert (store.row["status"], store.row["error"]) == ("failed", "processing_failed")


def test_attempts_that_died_silently_are_counted_too() -> None:
    store = FakeStore()
    outcome = handle(store, pipeline(store), job(MAX_ATTEMPTS + 1))
    assert outcome.reason == "processing_failed"
    assert "download" not in store.log  # the paper that kills workers is not opened again


def test_a_message_that_names_no_paper_is_dropped() -> None:
    store = FakeStore()
    assert handle(store, pipeline(store), job(paper="eq.*")).result == "skipped"
    assert store.log == ["done 7"]


def test_drain_empties_the_queue() -> None:
    store = FakeStore(jobs=[job(), Job(8, 1, PAPER)])
    drained = drain(store, pipeline(store), 60)
    assert [o.result for o in drained.outcomes] == ["ready", "ready"] and not drained.out_of_time


def test_drain_stops_taking_jobs_when_time_is_short() -> None:
    store = FakeStore(jobs=[job(), Job(8, 1, PAPER)])
    ticks = itertools.count(0, 40)
    drained = drain(store, pipeline(store), 60, clock=lambda: next(ticks))
    assert len(drained.outcomes) == 1 and drained.out_of_time and store.waiting() == 1


def test_a_job_stays_hidden_longer_than_a_worker_may_run() -> None:
    from litlens_worker.app import TIMEOUT_SECONDS

    assert VISIBILITY_SECONDS > TIMEOUT_SECONDS

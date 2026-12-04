"""Taking jobs from the `parse_jobs` queue (ADR 0015).

A job is hidden while a worker holds it. Success or a refusal removes it. A fault puts it back
after a pause; a crash brings it back when its hiding time runs out. After three attempts the
paper is marked failed and the job removed, so nothing is retried for ever.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

from litlens_worker.pipeline import Outcome, Pipeline
from litlens_worker.store import Job, Queue, Store

log = logging.getLogger("litlens.worker")

MAX_ATTEMPTS = 3
#: How long a taken job stays hidden: longer than a worker may run (see app.TIMEOUT_SECONDS), so
#: two workers never hold one job.
VISIBILITY_SECONDS = 20 * 60
RETRY_DELAY_SECONDS = 60


def _paper_id(job: Job) -> str | None:
    try:
        return str(uuid.UUID(job.paper_id))
    except ValueError:
        return None


def _give_up(queue: Queue, store: Store, job: Job, paper_id: str) -> Outcome:
    # Matches nothing if the paper is gone, which is fine.
    store.update_paper(paper_id, {"status": "failed", "error": "processing_failed"})
    queue.done(job.msg_id)
    log.warning("paper %s failed after %d attempts", paper_id, job.attempt)
    return Outcome("failed", "processing_failed")


def handle(queue: Queue, pipeline: Pipeline, job: Job) -> Outcome:
    paper_id = _paper_id(job)
    if paper_id is None:
        queue.done(job.msg_id)
        log.warning("job %d names no paper; dropped", job.msg_id)
        return Outcome("skipped")
    if job.attempt > MAX_ATTEMPTS:
        # Every earlier attempt died without saying anything.
        return _give_up(queue, pipeline.store, job, paper_id)
    try:
        outcome = pipeline.process(paper_id, last_attempt=job.attempt >= MAX_ATTEMPTS)
    except Exception as error:  # a worker must survive any one paper
        # The type only: a library's message may quote the paper.
        log.warning("paper %s attempt %d: %s", paper_id, job.attempt, type(error).__name__)
        if job.attempt >= MAX_ATTEMPTS:
            return _give_up(queue, pipeline.store, job, paper_id)
        queue.retry(job.msg_id, RETRY_DELAY_SECONDS)
        return Outcome("skipped")
    queue.done(job.msg_id)
    return outcome


@dataclass
class Drained:
    outcomes: list[Outcome]
    #: True if it stopped for lack of time, with jobs perhaps still waiting.
    out_of_time: bool


def drain(
    queue: Queue,
    pipeline: Pipeline,
    budget_seconds: float,
    only_paper: str | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Drained:
    """Work through the queue until it is empty, or too little time is left to start another."""
    started = clock()
    outcomes: list[Outcome] = []
    while clock() - started < budget_seconds:
        job = queue.read(VISIBILITY_SECONDS, only_paper)
        if job is None:
            return Drained(outcomes, out_of_time=False)
        outcomes.append(handle(queue, pipeline, job))
    return Drained(outcomes, out_of_time=True)

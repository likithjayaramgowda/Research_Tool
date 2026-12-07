"""Modal: a thin wrapper around the pipeline, and nothing more (ADR 0015).

Four functions:

* `wake` is a web endpoint the API pokes when an upload finishes. Modal's proxy auth refuses a
  caller without the token pair, so a stranger cannot start anything.
* `process_queue` does the work, at most two containers at once.
* `backstop` runs every thirty minutes on a tiny container and starts `process_queue` only if a job
  is waiting: a missed poke, a retry, or a job whose worker died.
* `refresh_metadata` is run by hand (`modal run -m litlens_worker.app::refresh_metadata`) to fill
  authors and year for ready papers that lack them (backfill.py). A dry run unless `--write` is
  given. Nothing calls it on its own.

Deploy from the repository root: `uv run modal deploy -m litlens_worker.app` (docs/deploy.md).

The pipeline itself is imported inside the functions, because the two images differ: the small
one has no Docling.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

import modal

if TYPE_CHECKING:
    from litlens_worker.pipeline import Pipeline
    from litlens_worker.store import Queue

APP_NAME = "litlens-worker"
#: A Modal secret holding SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY. Created by the owner.
SECRET_NAME = "litlens-supabase"
SECRET_KEYS = ["SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"]

MAX_CONTAINERS = 2
TIMEOUT_SECONDS = 15 * 60
#: A container stops taking new jobs after this long, leaving the last one time to finish.
DRAIN_BUDGET_SECONDS = 5 * 60
#: Every run costs a little of a $1 monthly allowance, so this is not frequent.
BACKSTOP_MINUTES = 30
#: How long an idle container waits for more work. Idle time is billed.
SCALEDOWN_SECONDS = 30
MODELS_PATH = "/opt/docling-models"
REQUIREMENTS = Path(__file__).resolve().parents[1] / "modal-requirements.txt"
TORCH_INDEX = "https://download.pytorch.org/whl/cpu"

#: The small image's packages, at the versions in uv.lock (a test keeps them in step).
LIGHT_PACKAGES = ["fastapi==0.165.0", "httpx2==2.16.2"]


def _skip(path: Path) -> bool:
    return "__pycache__" in path.parts


def _with_source(image: modal.Image) -> modal.Image:
    # Not only .py files: the tokenizer lives beside the code.
    return image.add_local_python_source("litlens_core", "litlens_worker", ignore=_skip)


# Docling and its models are baked in, so a cold start downloads nothing.
parse_image = _with_source(
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("libgl1", "libglib2.0-0")
    .uv_pip_install(
        requirements=[str(REQUIREMENTS)],
        extra_index_url=TORCH_INDEX,
        extra_options="--index-strategy unsafe-best-match",
    )
    # Hugging Face's Xet transfer stalled on these files (2026-12-04); plain HTTPS does not.
    .env({"HF_HUB_DISABLE_XET": "1"})
    .run_commands(f"docling-tools models download layout tableformer -o {MODELS_PATH}")
    .env({"HF_HUB_OFFLINE": "1"})
)
light_image = _with_source(
    modal.Image.debian_slim(python_version="3.12").uv_pip_install(*LIGHT_PACKAGES)
)

app = modal.App(APP_NAME)
secret = modal.Secret.from_name(SECRET_NAME, required_keys=SECRET_KEYS)


@lru_cache(maxsize=1)
def _pipeline() -> tuple[Queue, Pipeline]:
    """Built once per container, so Docling's models load once."""
    from litlens_worker.build import build_pipeline, parsers

    return build_pipeline(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_ROLE_KEY"],
        parsers("docling", MODELS_PATH),
    )


def run_queue(queue: Queue, pipeline: Pipeline, again: Callable[[], object]) -> list[str]:
    """Empty the queue; if time ran out with work left, start another run."""
    from litlens_worker.jobs import drain

    done = drain(queue, pipeline, DRAIN_BUDGET_SECONDS)
    if done.out_of_time and queue.waiting():
        again()
    return [outcome.result for outcome in done.outcomes]


def start_if_waiting(queue: Queue, start: Callable[[], object]) -> int:
    waiting = queue.waiting()
    if waiting:
        start()
    return waiting


def _log_to_stdout() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)


@app.function(
    image=parse_image,
    secrets=[secret],
    cpu=4.0,
    # Peak was 2.2 GB (ADR 0015); 4 GB leaves room and halves the memory bill.
    memory=4096,
    timeout=TIMEOUT_SECONDS,
    max_containers=MAX_CONTAINERS,
    scaledown_window=SCALEDOWN_SECONDS,
    # Retries are the queue's business (jobs.py), so they survive a lost container.
    retries=0,
)
def process_queue() -> list[str]:
    _log_to_stdout()
    queue, pipeline = _pipeline()
    return run_queue(queue, pipeline, process_queue.spawn)


@app.function(image=light_image, max_containers=1, timeout=60, scaledown_window=2)
@modal.fastapi_endpoint(method="POST", requires_proxy_auth=True)
def wake() -> dict[str, bool]:
    """Takes no input: the queue says what to do, so a caller can ask for nothing else."""
    process_queue.spawn()
    return {"woken": True}


@app.function(
    image=light_image,
    secrets=[secret],
    schedule=modal.Period(minutes=BACKSTOP_MINUTES),
    cpu=0.125,
    memory=256,
    timeout=120,
    scaledown_window=2,
)
def backstop() -> int:
    from litlens_worker.store import SupabaseStore, client

    queue = SupabaseStore(
        client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    )
    return start_if_waiting(queue, process_queue.spawn)


@app.function(
    image=parse_image,
    secrets=[secret],
    cpu=1.0,
    memory=2048,
    timeout=TIMEOUT_SECONDS,
    max_containers=1,
    scaledown_window=2,
    retries=0,
)
def refresh_metadata(write: bool = False) -> dict[str, dict[str, object]]:
    from litlens_worker.arxiv import ArxivClient
    from litlens_worker.backfill import refresh_all
    from litlens_worker.pdfium_parser import PdfiumParser
    from litlens_worker.store import SupabaseStore, client

    _log_to_stdout()
    store = SupabaseStore(
        client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_SERVICE_ROLE_KEY"])
    )
    outcomes = refresh_all(store, PdfiumParser(), ArxivClient(), write=write)
    return {paper_id: dict(outcome) for paper_id, outcome in outcomes.items()}

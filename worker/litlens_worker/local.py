"""Run the worker on this machine against the LOCAL Supabase, without Modal.

    uv run python -m litlens_worker.local --watch            # keep taking jobs
    uv run python -m litlens_worker.local                    # empty the queue once
    uv run python -m litlens_worker.local --paper <id> --wait 60
    uv run python -m litlens_worker.local --delete-accounts  # finish requested deletions, then stop
    uv run python -m litlens_worker.local --refresh-metadata  # say what is missing (dry run)
    uv run python -m litlens_worker.local --refresh-metadata --write  # fill it
    uv run python -m litlens_worker.local --add-headers [--write]  # chunker v1 headers, in place

It asks `supabase status` for the local service-role key and keeps it in this process: no file,
no environment variable, no output. It refuses any URL that is not on this machine, so it can
never act on the hosted project.
"""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import time
from collections.abc import Callable
from typing import cast
from urllib.parse import urlsplit

from litlens_worker.arxiv import ArxivClient
from litlens_worker.backfill import refresh_all
from litlens_worker.build import build_pipeline, parsers
from litlens_worker.deletion import DeletionStore, delete_requested
from litlens_worker.embedder import EdgeEmbedder
from litlens_worker.headers import upgrade_all
from litlens_worker.jobs import drain
from litlens_worker.pdfium_parser import PdfiumParser
from litlens_worker.tokens import count_tokens

LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class NotLocalError(Exception):
    pass


def _status() -> str:
    return subprocess.run(
        ["supabase", "status", "-o", "json"], check=True, capture_output=True, text=True
    ).stdout


def local_target(status: Callable[[], str] = _status) -> tuple[str, str]:
    """The local project's URL and service-role key."""
    found = cast(dict[str, str], json.loads(status()))
    url = found["API_URL"]
    if urlsplit(url).hostname not in LOCAL_HOSTS:
        raise NotLocalError(
            f"refusing to run against {url!r}: this runner is for local Supabase only"
        )
    return url, found["SERVICE_ROLE_KEY"]


def main(argv: list[str] | None = None) -> int:
    options = argparse.ArgumentParser(description="Run the LitLens worker locally.")
    options.add_argument("--paper", help="only this paper's job")
    options.add_argument("--watch", action="store_true", help="keep running")
    options.add_argument("--wait", type=float, default=0, help="seconds to wait for a job")
    options.add_argument("--parser", choices=["auto", "docling", "pdfium"], default="auto")
    options.add_argument("--models", help="folder of pre-downloaded Docling models")
    options.add_argument("--pause", type=float, default=0, help="seconds between progress writes")
    options.add_argument(
        "--refresh-metadata",
        action="store_true",
        help="list missing authors and year that arXiv can fill for ready papers, then stop",
    )
    options.add_argument(
        "--add-headers",
        action="store_true",
        help="give papers made by chunker v0 their headers in place (dry run unless --write)",
    )
    options.add_argument(
        "--write", action="store_true", help="with --refresh-metadata or --add-headers: do it"
    )
    options.add_argument(
        "--delete-accounts",
        action="store_true",
        help="finish the account deletions students asked for, then stop",
    )
    args = options.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # httpx2 logs every request URL at INFO; they are noise here.
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    url, key = local_target()
    store, pipeline = build_pipeline(
        url, key, parsers(args.parser, args.models), lambda: time.sleep(args.pause)
    )
    deletions = DeletionStore(store.http)
    if args.delete_accounts:
        print(json.dumps(delete_requested(deletions)), flush=True)
        return 0
    if args.refresh_metadata:
        results = refresh_all(store, PdfiumParser(), ArxivClient(), write=args.write)
        print(json.dumps(results), flush=True)
        return 0
    if args.add_headers:
        found = upgrade_all(store, EdgeEmbedder(store.http), count_tokens, write=args.write)
        print(json.dumps(found), flush=True)
        return 0
    deadline = time.monotonic() + args.wait
    while True:
        done = drain(store, pipeline, budget_seconds=3600, only_paper=args.paper)
        for outcome in done.outcomes:
            print(
                json.dumps({"result": outcome.result, "reason": outcome.reason, **outcome.stats}),
                flush=True,
            )
        if not args.watch and (done.outcomes or time.monotonic() >= deadline):
            return 0
        if args.watch:
            delete_requested(deletions)
        time.sleep(1)


if __name__ == "__main__":
    raise SystemExit(main())

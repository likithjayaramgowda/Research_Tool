"""Add or remove one test paper in the LOCAL demo library, for the browser tests.

    uv run python worker/tests/demo_local.py add      # prints the paper's id
    uv run python worker/tests/demo_local.py remove

It refuses any Supabase that is not on this machine (`local_target`).
"""

from __future__ import annotations

import hashlib
import sys

import pdfs
from litlens_worker.build import build_pipeline
from litlens_worker.demo import DemoPaper, DemoStore, add_paper, paper_id
from litlens_worker.local import local_target
from litlens_worker.pdfium_parser import PdfiumParser

#: Not an arXiv id that exists, so it can never collide with a real demo paper.
ARXIV_ID = "0000.00001"


def main(action: str) -> str:
    store, pipeline = build_pipeline(*local_target(), (PdfiumParser(), None))
    found = paper_id(ARXIV_ID)
    if action == "add":
        data = pdfs.normal()
        entry: DemoPaper = {
            "arxiv_id": ARXIV_ID,
            "version": "v1",
            "title": "Browser test demo paper",
            "licence_url": "",
            "sha256": hashlib.sha256(data).hexdigest(),
        }
        add_paper(store, DemoStore(store.http), pipeline, entry, data, again=True)
    elif action == "remove":
        store.http.delete("/rest/v1/papers", params={"id": f"eq.{found}"}).raise_for_status()
        store.remove_file(f"demo/{found}.pdf")
    else:
        raise SystemExit("add or remove")
    return found


if __name__ == "__main__":
    print(main(sys.argv[1]))

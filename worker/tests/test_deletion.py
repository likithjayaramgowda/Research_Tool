"""Delete my account, against a pretend Supabase: what goes, in what order, and re-running.

The real services are exercised in worker/integration/test_deletion_local.py.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest

from litlens_worker.deletion import (
    Counts,
    DeletionStore,
    delete_account,
    delete_requested,
    remove_folder,
)
from litlens_worker.store import StoreError

A = "00000000-0000-0000-0000-00000000000a"
B = "00000000-0000-0000-0000-00000000000b"


@dataclass
class Fake:
    requests: list[str] = field(default_factory=lambda: [A])
    #: folder -> file names, as Storage would list them.
    folders: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    #: "METHOD path" that answers 500.
    broken: set[str] = field(default_factory=set[str])
    #: Files that Storage will not remove.
    stuck: set[str] = field(default_factory=set[str])
    missing: set[str] = field(default_factory=set[str])
    done: list[str] = field(default_factory=list[str])

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path, query = request.url.path, dict(request.url.params)
        body: Any = json.loads(request.content) if request.content else None
        if f"{request.method} {path}" in self.broken:
            return httpx2.Response(500)
        if path == "/rest/v1/rpc/pending_account_deletions":
            return httpx2.Response(200, json=self.requests)
        if path == "/rest/v1/collections" and request.method == "DELETE":
            assert query["is_demo"] == "is.false"
            owner = query["owner_id"].removeprefix("eq.")
            self.done.append(f"topics {owner}")
            return httpx2.Response(200, json=[{"id": "t1"}, {"id": "t2"}])
        if path == "/storage/v1/object/list/papers":
            names = self.folders.get(body["prefix"], [])[: body["limit"]]
            # A sub-folder is listed with no id.
            return httpx2.Response(
                200, json=[{"name": n, "id": "i"} for n in names] + [{"name": "dir", "id": None}]
            )
        if path == "/storage/v1/object/papers" and request.method == "DELETE":
            removed: list[dict[str, str]] = []
            for full in body["prefixes"]:
                folder, name = full.split("/")
                if name not in self.stuck:
                    self.folders[folder].remove(name)
                    self.done.append(f"file {full}")
                    removed.append({"name": full})
            return httpx2.Response(200, json=removed)
        if path.startswith("/auth/v1/admin/users/") and request.method == "DELETE":
            user = path.rsplit("/", 1)[1]
            if user in self.missing:
                return httpx2.Response(404)
            self.done.append(f"user {user}")
            return httpx2.Response(200, json={})
        raise AssertionError(f"unexpected {request.method} {path}")

    def store(self) -> DeletionStore:
        return DeletionStore(
            httpx2.Client(base_url="http://x", transport=httpx2.MockTransport(self.handle))
        )


def test_topics_then_files_then_the_account_and_only_that_students() -> None:
    fake = Fake(folders={A: ["1.pdf", "2.pdf"], B: ["3.pdf"], "demo": ["d.pdf"]})
    counts = delete_requested(fake.store())
    assert counts == {"accounts": 1, "topics": 2, "files": 2, "failed": 0}
    assert fake.done == [f"topics {A}", f"file {A}/1.pdf", f"file {A}/2.pdf", f"user {A}"]
    assert fake.folders[B] == ["3.pdf"] and fake.folders["demo"] == ["d.pdf"]


def test_more_files_than_one_call_takes_are_all_removed() -> None:
    fake = Fake(folders={A: [f"{n}.pdf" for n in range(250)]})
    assert remove_folder(fake.store(), A) == 250
    assert fake.folders[A] == []


def test_no_request_means_nothing_is_touched() -> None:
    fake = Fake(requests=[])
    assert delete_requested(fake.store())["accounts"] == 0
    assert fake.done == []


@pytest.mark.parametrize(
    "broken",
    [
        "DELETE /rest/v1/collections",
        "POST /storage/v1/object/list/papers",
        "DELETE /storage/v1/object/papers",
    ],
)
def test_the_account_stays_until_everything_before_it_is_gone(broken: str) -> None:
    fake = Fake(folders={A: ["1.pdf"]}, broken={broken})
    assert delete_requested(fake.store())["failed"] == 1
    assert f"user {A}" not in fake.done
    # The next run, with the fault gone, finishes the job.
    fake.broken.clear()
    assert delete_requested(fake.store())["accounts"] == 1
    assert fake.folders[A] == [] and fake.done[-1] == f"user {A}"


def test_a_file_that_will_not_go_keeps_the_account() -> None:
    fake = Fake(folders={A: ["1.pdf"]}, stuck={"1.pdf"})
    with pytest.raises(StoreError, match="still there"):
        delete_account(fake.store(), A, Counts())
    assert f"user {A}" not in fake.done


def test_an_account_that_is_already_gone_counts_as_done() -> None:
    fake = Fake(missing={A})
    assert delete_requested(fake.store()) == {
        "accounts": 1,
        "topics": 2,
        "files": 0,
        "failed": 0,
    }


def test_one_failure_does_not_stop_the_others_and_an_odd_id_is_never_used() -> None:
    fake = Fake(requests=["demo", B], folders={"demo": ["d.pdf"]})
    counts = delete_requested(fake.store())
    assert (counts["accounts"], counts["failed"]) == (1, 1)
    assert fake.folders["demo"] == ["d.pdf"]
    assert [step for step in fake.done if step.startswith("user")] == [f"user {B}"]


def test_the_log_counts_and_names_nobody(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="litlens.deletion")
    delete_requested(Fake(folders={A: ["secret-name.pdf"]}).store())
    delete_requested(Fake(broken={"DELETE /rest/v1/collections"}).store())
    text = caplog.text
    assert "1 accounts" in text and "not deleted" in text
    assert A not in text and "secret-name" not in text

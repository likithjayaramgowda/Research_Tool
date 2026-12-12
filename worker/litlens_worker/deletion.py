"""Delete my account (R14, slice 4.4). Run by the worker, which alone holds the service-role key.

A student's request is a row the database keeps until their auth user is gone (migration
20261216090000). For each request, in this order:

1. their topics, and with them every paper, passage, saved question and answer;
2. every file in their folder;
3. the auth user, and with it their profile, usage rows and the request itself.

Each step is harmless to repeat, and the request only disappears at the last one, so a run that
stops half-way is finished by the next: the backstop looks every thirty minutes.

The demo cannot be reached from here: its topics have no owner and its files are under `demo/`,
while everything below is filtered by a user id that must be a UUID.

Only counts are ever logged: no user id, no paper id, no file name.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import asdict, dataclass
from typing import cast

import httpx2

from litlens_worker.store import BUCKET, Row, StoreError

#: Files listed, and removed, per Storage call.
FILES_PER_CALL = 100
#: A library holds 30 papers, so this is far more than enough; it stops a loop that gets nowhere.
MAX_ROUNDS = 20

log = logging.getLogger("litlens.deletion")


@dataclass
class Counts:
    accounts: int = 0
    topics: int = 0
    files: int = 0
    #: Requests that could not be finished this time; they are still there for the next run.
    failed: int = 0


@dataclass
class DeletionStore:
    http: httpx2.Client

    def _ok(self, response: httpx2.Response, doing: str) -> object:
        if not response.is_success:
            raise StoreError(f"{doing}: status {response.status_code}")
        return response.json() if response.content else None

    def pending(self) -> list[str]:
        response = self.http.post("/rest/v1/rpc/pending_account_deletions", json={})
        return cast(list[str], self._ok(response, "listing deletion requests"))

    def delete_topics(self, user_id: str) -> int:
        """The student's topics; the database takes their papers, passages and messages too."""
        response = self.http.delete(
            "/rest/v1/collections",
            params={"owner_id": f"eq.{user_id}", "is_demo": "is.false"},
            headers={"Prefer": "return=representation"},
        )
        return len(cast(list[Row], self._ok(response, "deleting topics")))

    def files(self, user_id: str) -> list[str]:
        """The first files in the student's folder."""
        response = self.http.post(
            f"/storage/v1/object/list/{BUCKET}",
            json={"prefix": user_id, "limit": FILES_PER_CALL},
        )
        entries = cast(list[Row], self._ok(response, "listing files"))
        # A folder in the listing has no id; only files are returned here.
        return [f"{user_id}/{entry['name']}" for entry in entries if entry.get("id")]

    def remove_files(self, paths: list[str]) -> int:
        response = self.http.request(
            "DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": paths}
        )
        return len(cast(list[Row], self._ok(response, "removing files")))

    def delete_user(self, user_id: str) -> None:
        response = self.http.delete(f"/auth/v1/admin/users/{user_id}")
        if response.status_code != 404:  # already gone is what was wanted
            self._ok(response, "deleting the account")


def remove_folder(store: DeletionStore, user_id: str) -> int:
    """Remove every file of this student's. Raises unless the folder ends up empty."""
    removed = 0
    for _ in range(MAX_ROUNDS):
        found = store.files(user_id)
        if not found:
            return removed
        count = store.remove_files(found)
        if count == 0:
            break
        removed += count
    raise StoreError("removing files: some are still there")


def delete_account(store: DeletionStore, user_id: str, counts: Counts) -> None:
    # The id goes into query strings and names a folder: it must be a UUID and nothing else.
    owner = str(uuid.UUID(user_id))
    counts.topics += store.delete_topics(owner)
    counts.files += remove_folder(store, owner)
    store.delete_user(owner)
    counts.accounts += 1


def delete_requested(store: DeletionStore) -> dict[str, int]:
    """Finish every pending request. One that fails does not stop the others."""
    counts = Counts()
    for user_id in store.pending():
        try:
            delete_account(store, user_id, counts)
        except (StoreError, ValueError, httpx2.HTTPError) as error:
            # The type and our own message only: nothing that names anyone.
            reason = str(error) if isinstance(error, StoreError) else type(error).__name__
            log.warning("an account was not deleted: %s", reason)
            counts.failed += 1
    if counts.accounts or counts.failed:
        log.info(
            "deletion: %d accounts (%d topics, %d files), %d failed",
            counts.accounts,
            counts.topics,
            counts.files,
            counts.failed,
        )
    return asdict(counts)

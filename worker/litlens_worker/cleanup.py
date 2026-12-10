"""The daily clean-up (D9, D39). Run by the worker, which alone holds the service-role key.

1. The papers of students not seen for more than 30 days are deleted, with their passages,
   and so are their saved questions and answers. The database decides which
   (`delete_stale_papers`), and it never includes the demo.
2. Every stored file that no paper points at is removed: the ones from step 1, and any left by
   an earlier run that failed half-way. Files go through the Storage API, because deleting their
   rows with SQL would leave the bytes behind.
3. Anonymous demo sessions unused for more than 7 days are deleted, and their usage rows with
   them. Only Supabase Auth's admin API can do that.

Only counts are ever logged: no user id, no paper id, no file name.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import cast

import httpx2

from litlens_worker.store import BUCKET, Row, StoreError

#: A demo session is deleted once it has been unused for MORE than this.
ANONYMOUS_UNUSED = timedelta(days=7)
USERS_PER_PAGE = 200
#: Files removed per Storage call.
FILES_PER_CALL = 100

log = logging.getLogger("litlens.cleanup")


@dataclass
class Counts:
    libraries: int = 0
    papers: int = 0
    chunks: int = 0
    messages: int = 0
    files: int = 0
    anonymous_users: int = 0
    #: Demo sessions that should have gone but could not be deleted this time.
    failed: int = 0


@dataclass
class CleanupStore:
    http: httpx2.Client

    def _ok(self, response: httpx2.Response, doing: str) -> object:
        if not response.is_success:
            raise StoreError(f"{doing}: status {response.status_code}")
        return response.json() if response.content else None

    def delete_stale_papers(self, dry_run: bool) -> dict[str, int]:
        response = self.http.post("/rest/v1/rpc/delete_stale_papers", json={"dry_run": dry_run})
        return cast(dict[str, int], self._ok(response, "deleting inactive libraries' papers"))

    def orphaned_files(self) -> list[str]:
        """Up to a thousand stored files that no paper points at."""
        response = self.http.post("/rest/v1/rpc/orphaned_files", json={})
        return cast(list[str], self._ok(response, "listing orphaned files"))

    def remove_files(self, paths: list[str]) -> int:
        response = self.http.request(
            "DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": paths}
        )
        return len(cast(list[Row], self._ok(response, "removing files")))

    def users(self) -> Iterator[Row]:
        """Every account, a page at a time."""
        page = 1
        while True:
            response = self.http.get(
                "/auth/v1/admin/users", params={"page": page, "per_page": USERS_PER_PAGE}
            )
            found = cast(dict[str, list[Row]], self._ok(response, "listing users"))["users"]
            yield from found
            if len(found) < USERS_PER_PAGE:
                return
            page += 1

    def user(self, user_id: str) -> Row | None:
        response = self.http.get(f"/auth/v1/admin/users/{user_id}")
        if response.status_code == 404:
            return None
        return cast(Row, self._ok(response, "reading a user"))

    def last_used_day(self, user_id: str) -> date | None:
        """The latest day this session has a usage row: it asked something, or opened the demo."""
        response = self.http.get(
            "/rest/v1/usage_daily",
            params={"user_id": f"eq.{user_id}", "select": "day", "order": "day.desc", "limit": "1"},
        )
        rows = cast(list[Row], self._ok(response, "reading usage"))
        return date.fromisoformat(str(rows[0]["day"])) if rows else None

    def delete_user(self, user_id: str) -> None:
        self._ok(self.http.delete(f"/auth/v1/admin/users/{user_id}"), "deleting a demo session")


def _moment(value: object) -> datetime | None:
    return datetime.fromisoformat(str(value)) if value else None


def signed_in_recently(user: Row, cutoff: datetime) -> bool:
    """Was it created or signed in at or after the cutoff?"""
    moments = (_moment(user.get("created_at")), _moment(user.get("last_sign_in_at")))
    return any(m is not None and m >= cutoff for m in moments)


def unused_anonymous(store: CleanupStore, user: Row, now: datetime) -> bool:
    """Is this an anonymous session that nobody has used for more than 7 days?

    Anything other than a plain `true` for is_anonymous means it is not one: an account is never
    deleted on a guess.
    """
    if user.get("is_anonymous") is not True:
        return False
    cutoff = now - ANONYMOUS_UNUSED
    if signed_in_recently(user, cutoff):
        return False
    day = store.last_used_day(str(user["id"]))
    if day is None:
        return True
    # A usage row says which day, not what time, so the use is taken to be the end of that day.
    used_until = datetime.combine(day, time.max, UTC)
    return used_until < cutoff


def delete_unused_anonymous(store: CleanupStore, now: datetime, dry_run: bool) -> tuple[int, int]:
    """(deleted, or would delete; failed)."""
    # All found first: deleting while paging would shift the pages and skip accounts.
    doomed = [str(u["id"]) for u in store.users() if unused_anonymous(store, u, now)]
    if dry_run:
        return len(doomed), 0
    deleted = failed = 0
    for user_id in doomed:
        try:
            # Asked again just before: a visitor who signed in with Google a moment ago is the
            # same account, now a real one.
            current = store.user(user_id)
            if current is None or current.get("is_anonymous") is not True:
                continue
            store.delete_user(user_id)
            deleted += 1
        except StoreError as error:
            log.warning("a demo session was not deleted: %s", error)
            failed += 1
    return deleted, failed


def remove_orphaned_files(store: CleanupStore, dry_run: bool) -> int:
    # The demo's folder is never listed by the database; refused here as well.
    found = [path for path in store.orphaned_files() if not path.startswith("demo/")]
    if dry_run:
        return len(found)
    return sum(
        store.remove_files(found[start : start + FILES_PER_CALL])
        for start in range(0, len(found), FILES_PER_CALL)
    )


def clean_up(store: CleanupStore, now: datetime, dry_run: bool = False) -> dict[str, int]:
    """The whole run. With dry_run, counts what would go and changes nothing."""
    counts = Counts()
    stale = store.delete_stale_papers(dry_run)
    counts.libraries, counts.papers = stale["libraries"], stale["papers"]
    counts.chunks, counts.messages = stale["chunks"], stale["messages"]
    counts.files = remove_orphaned_files(store, dry_run)
    counts.anonymous_users, counts.failed = delete_unused_anonymous(store, now, dry_run)
    log.info(
        "clean-up%s: %d papers (%d passages) and %d messages of %d inactive libraries, "
        "%d files, %d unused demo sessions, %d failed",
        " (dry run, nothing deleted)" if dry_run else "",
        counts.papers,
        counts.chunks,
        counts.messages,
        counts.libraries,
        counts.files,
        counts.anonymous_users,
        counts.failed,
    )
    return asdict(counts)

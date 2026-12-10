"""The daily clean-up against a pretend Supabase: who goes, who stays, and what is logged.

Which papers are old enough is the database's decision (supabase/tests/database/cleanup.test.sql);
the real services are exercised in worker/integration/test_cleanup_local.py.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest

from litlens_worker import cleanup
from litlens_worker.cleanup import CleanupStore, clean_up, unused_anonymous
from litlens_worker.store import StoreError

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=UTC)


def ago(**delta: float) -> str:
    return (NOW - timedelta(**delta)).isoformat()


def visitor(name: str, created: str, signed_in: str | None = None, anonymous: object = True) -> Any:
    return {
        "id": name,
        "is_anonymous": anonymous,
        "created_at": created,
        "last_sign_in_at": signed_in or created,
    }


@dataclass
class Fake:
    users: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    #: user id -> the latest day it has a usage row.
    used: dict[str, str] = field(default_factory=dict[str, str])
    stale: dict[str, int] = field(
        default_factory=lambda: {"libraries": 0, "papers": 0, "chunks": 0, "messages": 0}
    )
    orphans: list[str] = field(default_factory=list[str])
    #: Users whose answer changes when asked again, just before deletion.
    changed: dict[str, dict[str, Any] | None] = field(
        default_factory=dict[str, dict[str, Any] | None]
    )
    undeletable: set[str] = field(default_factory=set[str])
    deleted: list[str] = field(default_factory=list[str])
    removed: list[list[str]] = field(default_factory=list[list[str]])
    dry_runs: list[bool] = field(default_factory=list[bool])

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        path, query = request.url.path, dict(request.url.params)
        body: Any = json.loads(request.content) if request.content else None
        if path == "/rest/v1/rpc/delete_stale_papers":
            self.dry_runs.append(body["dry_run"])
            return httpx2.Response(200, json=self.stale)
        if path == "/rest/v1/rpc/orphaned_files":
            return httpx2.Response(200, json=self.orphans)
        if path == "/storage/v1/object/papers" and request.method == "DELETE":
            self.removed.append(body["prefixes"])
            return httpx2.Response(200, json=[{"name": p} for p in body["prefixes"]])
        if path == "/auth/v1/admin/users":
            page, size = int(query["page"]), int(query["per_page"])
            return httpx2.Response(200, json={"users": self.users[(page - 1) * size : page * size]})
        if path.startswith("/auth/v1/admin/users/"):
            name = path.rsplit("/", 1)[1]
            if request.method == "DELETE":
                if name in self.undeletable:
                    return httpx2.Response(500)
                self.deleted.append(name)
                return httpx2.Response(200, json={})
            found = (
                self.changed[name]
                if name in self.changed
                else next(u for u in self.users if u["id"] == name)
            )
            return httpx2.Response(200, json=found) if found else httpx2.Response(404)
        if path == "/rest/v1/usage_daily":
            day = self.used.get(query["user_id"].removeprefix("eq."))
            return httpx2.Response(200, json=[{"day": day}] if day else [])
        raise AssertionError(f"unexpected {request.method} {path}")

    def store(self) -> CleanupStore:
        return CleanupStore(
            httpx2.Client(base_url="http://x", transport=httpx2.MockTransport(self.handle))
        )


# ── which demo sessions are unused ──────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("created", "signed_in", "unused"),
    [
        (ago(days=8), None, True),
        (ago(days=7, seconds=1), None, True),
        (ago(days=7), None, False),  # exactly 7 days is not MORE than 7
        (ago(days=6), None, False),
        (ago(days=30), ago(days=2), False),  # old, but signed in again lately
    ],
)
def test_a_session_with_no_usage_is_judged_by_when_it_was_made(
    created: str, signed_in: str | None, unused: bool
) -> None:
    fake = Fake()
    assert unused_anonymous(fake.store(), visitor("v", created, signed_in), NOW) is unused


@pytest.mark.parametrize(
    ("day", "unused"),
    [
        ("2026-12-20", False),  # today
        ("2026-12-13", False),  # seven days ago: the end of that day is inside the week
        ("2026-12-12", True),
    ],
)
def test_a_recent_visit_keeps_an_old_session(day: str, unused: bool) -> None:
    fake = Fake(used={"v": day})
    assert unused_anonymous(fake.store(), visitor("v", ago(days=40)), NOW) is unused


@pytest.mark.parametrize("anonymous", [False, None, "true", 1])
def test_anything_not_plainly_anonymous_is_never_deleted(anonymous: object) -> None:
    account = visitor("student", ago(days=400), anonymous=anonymous)
    fake = Fake(users=[account])
    # Asked directly as well: the re-check before deleting would hide a mistake here.
    assert unused_anonymous(fake.store(), account, NOW) is False
    assert clean_up(fake.store(), NOW)["anonymous_users"] == 0
    assert fake.deleted == []


# ── the run ─────────────────────────────────────────────────────────────────────────────────
def busy_fake() -> Fake:
    return Fake(
        users=[
            visitor("old", ago(days=20)),
            visitor("new", ago(days=1)),
            visitor("student", ago(days=90), anonymous=False),
        ],
        stale={"libraries": 1, "papers": 2, "chunks": 90, "messages": 4},
        orphans=["u1/a.pdf", "u1/b.pdf"],
    )


def test_a_run_deletes_old_papers_their_files_and_unused_sessions() -> None:
    fake = busy_fake()
    assert clean_up(fake.store(), NOW) == {
        "libraries": 1,
        "papers": 2,
        "chunks": 90,
        "messages": 4,
        "files": 2,
        "anonymous_users": 1,
        "failed": 0,
    }
    assert fake.dry_runs == [False]
    assert fake.removed == [["u1/a.pdf", "u1/b.pdf"]]
    assert fake.deleted == ["old"]


def test_a_dry_run_counts_and_deletes_nothing() -> None:
    fake = busy_fake()
    counts = clean_up(fake.store(), NOW, dry_run=True)
    assert (counts["papers"], counts["files"], counts["anonymous_users"]) == (2, 2, 1)
    assert fake.dry_runs == [True]
    assert fake.removed == [] and fake.deleted == []


def test_a_demo_file_is_never_removed_even_if_the_database_listed_it() -> None:
    fake = Fake(orphans=["demo/paper.pdf", "u1/a.pdf"])
    assert clean_up(fake.store(), NOW)["files"] == 1
    assert fake.removed == [["u1/a.pdf"]]


def test_with_nothing_to_remove_storage_is_not_called() -> None:
    fake = Fake()
    clean_up(fake.store(), NOW)
    assert fake.removed == []


def test_many_files_go_in_batches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cleanup, "FILES_PER_CALL", 2)
    fake = Fake(orphans=[f"u/{n}.pdf" for n in range(5)])
    assert clean_up(fake.store(), NOW)["files"] == 5
    assert [len(batch) for batch in fake.removed] == [2, 2, 1]


def test_every_page_of_users_is_looked_at(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cleanup, "USERS_PER_PAGE", 2)
    fake = Fake(users=[visitor(f"v{n}", ago(days=20)) for n in range(5)])
    assert clean_up(fake.store(), NOW)["anonymous_users"] == 5
    assert fake.deleted == ["v0", "v1", "v2", "v3", "v4"]


@pytest.mark.parametrize(
    "now_is", [visitor("v", ago(days=20), anonymous=False), None], ids=["signed in", "gone"]
)
def test_a_session_that_changed_since_the_list_is_left_alone(now_is: Any) -> None:
    fake = Fake(users=[visitor("v", ago(days=20))], changed={"v": now_is})
    assert clean_up(fake.store(), NOW)["anonymous_users"] == 0
    assert fake.deleted == []


def test_one_failed_deletion_does_not_stop_the_rest() -> None:
    fake = Fake(users=[visitor("a", ago(days=20)), visitor("b", ago(days=20))], undeletable={"a"})
    counts = clean_up(fake.store(), NOW)
    assert (counts["anonymous_users"], counts["failed"], fake.deleted) == (1, 1, ["b"])


def test_a_failing_database_is_an_error_not_a_silent_zero() -> None:
    store = CleanupStore(
        httpx2.Client(
            base_url="http://x", transport=httpx2.MockTransport(lambda _: httpx2.Response(500))
        )
    )
    with pytest.raises(StoreError, match="status 500"):
        clean_up(store, NOW)


def test_the_log_has_counts_and_no_ids_or_file_names(caplog: pytest.LogCaptureFixture) -> None:
    fake = busy_fake()
    fake.users.append(visitor("stubborn-id", ago(days=20)))
    fake.undeletable = {"stubborn-id"}
    with caplog.at_level(logging.INFO, logger="litlens"):
        clean_up(fake.store(), NOW)
    said = " ".join(r.getMessage() for r in caplog.records if r.name == "litlens.cleanup")
    assert "2 papers (90 passages) and 4 messages of 1 inactive libraries" in said
    assert "2 files, 1 unused demo sessions" in said
    for private in ("old", "stubborn-id", "u1/a.pdf", "student"):
        assert private not in said.split()
        assert f"/{private}" not in said
    assert "stubborn-id" not in said and "u1/" not in said

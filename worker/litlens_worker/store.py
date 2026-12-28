"""The worker's calls to Supabase, with the SERVICE-ROLE key (D22: only the worker holds it).

The key skips row-level security, so everything here is deliberately narrow: one paper by id,
its own file, and the queue. The key reaches this module as a header on a client; it is never
logged, and error messages carry only status codes.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol, cast
from urllib.parse import quote

import httpx2

BUCKET = "papers"
#: The one demo collection (D21): a fixed id, written into the first migration.
DEMO_COLLECTION_ID = "00000000-0000-0000-0000-0000000000de"
Row = dict[str, Any]


class StoreError(Exception):
    pass


@dataclass(frozen=True)
class Job:
    msg_id: int
    #: How many times this job has now been taken, this time included.
    attempt: int
    #: As found in the message: a hint, not to be trusted.
    paper_id: str


class Store(Protocol):
    def paper(self, paper_id: str) -> Row | None: ...
    def update_paper(self, paper_id: str, values: Mapping[str, Any]) -> bool: ...
    def download(self, path: str) -> bytes | None: ...
    def remove_file(self, path: str) -> None: ...
    def replace_chunks(self, paper_id: str, rows: list[Row]) -> bool: ...
    def has_published_answers(self, paper_id: str) -> bool: ...


class Queue(Protocol):
    def read(self, visibility_seconds: int, only_paper: str | None = None) -> Job | None: ...
    def done(self, msg_id: int) -> None: ...
    def retry(self, msg_id: int, delay_seconds: int) -> None: ...
    def waiting(self) -> int: ...


def client(url: str, service_key: str) -> httpx2.Client:
    return httpx2.Client(
        base_url=url.rstrip("/"),
        headers={"apikey": service_key, "Authorization": f"Bearer {service_key}"},
        # The embed function's first call after a quiet spell loads the model.
        timeout=httpx2.Timeout(120.0, connect=15.0),
    )


@dataclass
class SupabaseStore:
    http: httpx2.Client

    def _ok(self, response: httpx2.Response, doing: str) -> object:
        if not response.is_success:
            raise StoreError(f"{doing}: status {response.status_code}")
        return response.json() if response.content else None

    def _rpc(self, function: str, args: Row) -> object:
        return self._ok(self.http.post(f"/rest/v1/rpc/{function}", json=args), function)

    # ── papers ──────────────────────────────────────────────────────────────────────────────
    def paper(self, paper_id: str) -> Row | None:
        response = self.http.get(
            "/rest/v1/papers",
            params={
                "id": f"eq.{paper_id}",
                "select": (
                    "id,collection_id,status,storage_path,file_size_bytes,"
                    "title,authors,year,arxiv_id,metadata_sources"
                ),
            },
        )
        rows = cast(list[Row], self._ok(response, "reading the paper"))
        return rows[0] if rows else None

    def papers_missing_metadata(self) -> list[str]:
        """Ready papers with no authors, year or arXiv ID, oldest first."""
        response = self.http.get(
            "/rest/v1/papers",
            params={
                "status": "eq.ready",
                "or": "(year.is.null,authors.eq.[],arxiv_id.is.null)",
                "select": "id",
                "order": "created_at",
            },
        )
        rows = cast(list[Row], self._ok(response, "listing papers without metadata"))
        return [str(row["id"]) for row in rows]

    def update_paper(self, paper_id: str, values: Mapping[str, Any]) -> bool:
        """Change one paper. False if there is no such paper any more."""
        response = self.http.patch(
            "/rest/v1/papers",
            params={"id": f"eq.{paper_id}", "select": "id"},
            json=dict(values),
            headers={"Prefer": "return=representation"},
        )
        return bool(self._ok(response, "updating the paper"))

    def replace_chunks(self, paper_id: str, rows: list[Row]) -> bool:
        return self._rpc("replace_chunks", {"paper": paper_id, "new_chunks": rows}) is True

    def cited_chunk_ids(self) -> set[str]:
        """The id of every passage a published demo answer cites."""
        response = self.http.get("/rest/v1/demo_answers", params={"select": "answer"})
        answers = cast(list[Row], self._ok(response, "reading the demo answers"))
        return {
            str(chunk_id)
            for row in answers
            for sentence in cast(list[Row], row["answer"])
            for chunk_id in cast(list[str], sentence.get("citations") or [])
        }

    def has_published_answers(self, paper_id: str) -> bool:
        """Does any precomputed demo answer cite a passage of this paper?"""
        cited = self.cited_chunk_ids()
        if not cited:
            return False
        response = self.http.get(
            "/rest/v1/chunks",
            params={
                "select": "id",
                "paper_id": f"eq.{paper_id}",
                "id": f"in.({','.join(sorted(cited))})",
                "limit": "1",
            },
        )
        return bool(self._ok(response, "reading the cited passages"))

    # ── upgrading chunks in place (headers.py) ──────────────────────────────────────────────
    def papers_with_chunker(self, version: str, collection_id: str | None = None) -> list[str]:
        """Ready papers with at least one chunk made by this chunker version, oldest first."""
        params = {"status": "eq.ready", "select": "id,chunks!inner(id)", "order": "created_at"}
        params["chunks.chunker_version"] = f"eq.{version}"
        params["chunks.limit"] = "1"
        if collection_id:
            params["collection_id"] = f"eq.{collection_id}"
        rows = cast(list[Row], self._ok(self.http.get("/rest/v1/papers", params=params), "listing"))
        return [str(row["id"]) for row in rows]

    def chunks_at(self, paper_id: str, version: str) -> list[Row]:
        """A paper's chunks made by this chunker version, in reading order (no vectors)."""
        response = self.http.get(
            "/rest/v1/chunks",
            params={
                "paper_id": f"eq.{paper_id}",
                "chunker_version": f"eq.{version}",
                "select": "id,ordinal,section,text,is_reference,embedding_model",
                "order": "ordinal",
            },
        )
        return cast(list[Row], self._ok(response, "reading the paper's passages"))

    def update_chunk(self, chunk_id: str, values: Mapping[str, Any]) -> bool:
        """Change one passage in place, keeping its id. False if it is gone."""
        response = self.http.patch(
            "/rest/v1/chunks",
            params={"id": f"eq.{chunk_id}", "select": "id"},
            json=dict(values),
            headers={"Prefer": "return=representation"},
        )
        return bool(self._ok(response, "updating the passage"))

    # ── files ───────────────────────────────────────────────────────────────────────────────
    def download(self, path: str) -> bytes | None:
        """The stored object's bytes, or None if there is no such object."""
        response = self.http.get(f"/storage/v1/object/{BUCKET}/{quote(path)}")
        if response.status_code == 200:
            return response.content
        if response.status_code in (400, 404) and "not_found" in response.text.lower():
            return None
        raise StoreError(f"downloading the file: status {response.status_code}")

    def remove_file(self, path: str) -> None:
        response = self.http.request(
            "DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": [path]}
        )
        self._ok(response, "removing the file")

    # ── the queue ───────────────────────────────────────────────────────────────────────────
    def read(self, visibility_seconds: int, only_paper: str | None = None) -> Job | None:
        args: Row = {"visibility_seconds": visibility_seconds}
        if only_paper:
            args["only_paper"] = only_paper
        rows = cast(list[Row], self._rpc("parse_jobs_read", args))
        if not rows:
            return None
        row = rows[0]
        return Job(int(row["msg_id"]), int(row["read_count"]), str(row["paper_id"] or ""))

    def done(self, msg_id: int) -> None:
        self._rpc("parse_jobs_done", {"job": msg_id})

    def retry(self, msg_id: int, delay_seconds: int) -> None:
        self._rpc("parse_jobs_retry", {"job": msg_id, "delay_seconds": delay_seconds})

    def waiting(self) -> int:
        return cast(int, self._rpc("parse_jobs_waiting", {}))

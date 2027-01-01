"""Calls to Supabase made AS THE USER: the public anon key plus the user's own token.

There is no service-role key here and there must never be one (D22, D28). Every call is checked
by Supabase Auth, row-level security and the Storage policies exactly as if the browser had made
it. The API adds limits, readable errors and ordering; it adds no privilege.

Standard library only (no new dependency in the Vercel bundle). One HTTPS connection is opened
per API request and reused for that request's calls, because each new one costs a few hundred
milliseconds (decisions log, capacity estimates).
"""

from __future__ import annotations

import http.client
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import quote, urlencode, urlsplit

BUCKET = "papers"
TIMEOUT_SECONDS = 15.0
Row = dict[str, Any]


#: The topic a student starts with (D40).
DEFAULT_TOPIC_NAME = "My papers"


class SupabaseError(Exception):
    """Supabase could not be reached, or answered in a way the API has no meaning for."""


#: The database's two reasons for refusing to queue a paper: the site's month, or the student's.
MonthlyRefusal = Literal["processing_full", "student_limit_reached"]


class SignInAgainError(Exception):
    """The caller signed in too long ago to delete their account (slice 4.4)."""


class ProcessingFullError(Exception):
    """A month's processing places are gone, so this upload cannot be queued (D39)."""

    def __init__(self, reason: MonthlyRefusal) -> None:
        super().__init__(reason)
        self.reason: MonthlyRefusal = reason


@dataclass(frozen=True)
class Reply:
    status: int
    #: The decoded JSON body, or None if there was none (or it was not JSON).
    body: object = None


#: method, path with query, headers, body -> reply
Send = Callable[[str, str, Mapping[str, str], bytes | None], Reply]


class Connection:
    """One keep-alive connection to the Supabase project."""

    def __init__(self, url: str) -> None:
        parts = urlsplit(url)
        kind = (
            http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        )
        self._http = kind(parts.netloc, timeout=TIMEOUT_SECONDS)

    def send(self, method: str, path: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        try:
            self._http.request(method, path, body=body, headers=dict(headers))
            response = self._http.getresponse()
            raw = response.read()  # always drain, or the connection cannot be reused
        except (OSError, http.client.HTTPException) as error:
            self._http.close()
            raise SupabaseError(type(error).__name__) from error
        try:
            decoded: object = json.loads(raw) if raw else None
        except ValueError:
            decoded = None
        return Reply(response.status, decoded)

    def close(self) -> None:
        self._http.close()


def _rows(reply: Reply) -> list[Row]:
    body: Any = reply.body
    if not 200 <= reply.status < 300 or not isinstance(reply.body, list):
        raise SupabaseError(f"expected rows, got status {reply.status}")
    return cast(list[Row], body)


def _object(body: object) -> Row:
    return cast(Row, body) if isinstance(body, dict) else {}


def error_code(reply: Reply) -> str:
    """The `code` of a PostgREST error body. For the quota refusals (private.refuse) this is the
    word we sent, e.g. `allowance_spent`; `message` there is placeholder text."""
    return str(_object(reply.body).get("code") or "")


def error_message(reply: Reply) -> str:
    """The `message` of a PostgREST error body, or an empty string."""
    return str(_object(reply.body).get("message") or "")


@dataclass(frozen=True)
class User:
    id: str
    is_anonymous: bool


class UserSupabase:
    """The few calls the upload flow needs, each with this user's own token."""

    def __init__(self, url: str, anon_key: str, token: str, send: Send) -> None:
        self._url = url
        self._headers = {"apikey": anon_key, "Authorization": f"Bearer {token}"}
        self._send = send

    def _call(
        self,
        method: str,
        path: str,
        json_body: object = None,
        headers: Mapping[str, str] | None = None,
    ) -> Reply:
        sent = {**self._headers, "Accept": "application/json", **(headers or {})}
        body: bytes | None = None
        if json_body is not None:
            sent["Content-Type"] = "application/json"
            body = json.dumps(json_body).encode()
        return self._send(method, path, sent, body)

    # ── auth ────────────────────────────────────────────────────────────────────────────────
    def user(self) -> User | None:
        """Who this token belongs to, as Supabase Auth sees it; None if it is not valid."""
        reply = self._call("GET", "/auth/v1/user")
        if reply.status in (401, 403):
            return None
        found = _object(reply.body)
        if reply.status != 200 or not isinstance(found.get("id"), str):
            raise SupabaseError(f"auth answered {reply.status}")
        return User(id=found["id"], is_anonymous=found.get("is_anonymous") is not False)

    # ── usage ───────────────────────────────────────────────────────────────────────────────
    def record_usage(self, kind: str, amount: int = 1) -> Reply:
        """The one metering call (D22): counts `amount` of `kind` for whoever this token is."""
        return self._call("POST", "/rest/v1/rpc/record_usage", {"kind": kind, "amount": amount})

    def begin_question(self) -> str | None:
        """Take this user's one question slot (D39): its token, or None if one is running."""
        reply = self._call("POST", "/rest/v1/rpc/begin_question", {})
        if reply.status != 200:
            raise SupabaseError(f"the question slot could not be taken: {reply.status}")
        return reply.body if isinstance(reply.body, str) else None

    def end_question(self, token: str) -> None:
        reply = self._call("POST", "/rest/v1/rpc/end_question", {"held": token})
        if reply.status != 200:
            raise SupabaseError(f"the question slot was not freed: {reply.status}")

    # ── account (slice 4.4) ─────────────────────────────────────────────────────────────────
    def request_account_deletion(self) -> None:
        """Record that this user wants their own account deleted. It names no one: the database
        takes the account from the token, and refuses a sign-in older than 15 minutes."""
        reply = self._call("POST", "/rest/v1/rpc/request_account_deletion", {})
        if reply.status == 403 and error_message(reply) == "sign_in_again":
            raise SignInAgainError
        if reply.status not in (200, 204):
            raise SupabaseError(f"the deletion was not recorded: {reply.status}")

    # ── tables ──────────────────────────────────────────────────────────────────────────────
    def own_collection(self, user_id: str, topic: str | None = None) -> str | None:
        """This topic if it is the user's own; without one, their oldest (D40).

        The owner filter matters: RLS also lets everyone read the demo topics.
        `topic` must already be known to be a UUID: it goes into the query string.
        """
        wanted = {"select": "id", "owner_id": f"eq.{user_id}"}
        if topic:
            wanted["id"] = f"eq.{topic}"
        query = urlencode({**wanted, "order": "created_at,id", "limit": "1"})
        rows = _rows(self._call("GET", f"/rest/v1/collections?{query}"))
        return str(rows[0]["id"]) if rows else None

    def create_collection(self, user_id: str) -> str:
        reply = self._call(
            "POST",
            "/rest/v1/collections",
            {"owner_id": user_id, "name": DEFAULT_TOPIC_NAME},
            {"Prefer": "return=representation"},
        )
        return str(_rows(reply)[0]["id"])

    def own_papers(self, user_id: str) -> list[Row]:
        """The user's own papers: never the demo's, though RLS lets them read those too."""
        query = urlencode(
            {
                "select": (
                    "id,storage_path,file_size_bytes,status,created_at,collections!inner(owner_id)"
                ),
                "collections.owner_id": f"eq.{user_id}",
            }
        )
        return _rows(self._call("GET", f"/rest/v1/papers?{query}"))

    def own_paper(self, user_id: str, paper_id: str) -> Row | None:
        """One paper in the user's own library; None for anyone else's and for the demo's."""
        query = urlencode(
            {
                "select": "id,storage_path,status,file_size_bytes,collections!inner(owner_id)",
                "collections.owner_id": f"eq.{user_id}",
                "id": f"eq.{paper_id}",
            }
        )
        rows = _rows(self._call("GET", f"/rest/v1/papers?{query}"))
        return rows[0] if rows else None

    def mark_uploaded(self, paper_id: str) -> bool:
        """The one status step a user may take. False if the paper was no longer waiting.

        The database counts the paper against the month in the same step, and refuses it once
        the site's month, or this student's, is full.
        """
        query = urlencode({"id": f"eq.{paper_id}", "status": "eq.uploading"})
        reply = self._call(
            "PATCH",
            f"/rest/v1/papers?{query}",
            {"status": "uploaded"},
            {"Prefer": "return=representation"},
        )
        if reply.status == 409:
            reason = error_message(reply)
            if reason == "processing_full" or reason == "student_limit_reached":
                raise ProcessingFullError(reason)
        return bool(_rows(reply))

    def insert_paper(self, row: Row) -> Reply:
        return self._call("POST", "/rest/v1/papers", row, {"Prefer": "return=minimal"})

    def delete_paper(self, paper_id: str) -> list[Row]:
        """The deleted rows: empty if there was nothing this user may delete."""
        query = urlencode({"id": f"eq.{paper_id}"})
        reply = self._call(
            "DELETE", f"/rest/v1/papers?{query}", headers={"Prefer": "return=representation"}
        )
        return _rows(reply)

    def delete_unfinished(self, paper_ids: list[str]) -> int:
        """Delete these papers if they are STILL waiting for their file. Returns how many.

        The status filter is part of the delete itself, so a paper completed in the meantime
        is left alone.
        """
        query = urlencode({"id": f"in.({','.join(paper_ids)})", "status": "eq.uploading"})
        reply = self._call(
            "DELETE", f"/rest/v1/papers?{query}", headers={"Prefer": "return=representation"}
        )
        return len(_rows(reply))

    # ── questions (slice 2.3) ───────────────────────────────────────────────────────────────
    def hybrid_search(
        self,
        text: str,
        embedding: list[float],
        collection: str,
        match_count: int,
        candidates: int,
        rrf_k: int,
        only_papers: list[str] | None = None,
        per_paper: int | None = None,
    ) -> list[Row]:
        """D34's search as this user: RLS decides which chunks exist for them (security invoker).

        `only_papers` narrows it to the papers named with @ (D37); with two or more, `per_paper`
        is how many passages each one keeps.
        """
        narrowed: Row = {}
        if only_papers:
            narrowed = {"only_papers": only_papers, "per_paper": per_paper}
        reply = self._call(
            "POST",
            "/rest/v1/rpc/hybrid_search",
            {
                "query_text": text,
                # pgvector's text form; seven significant figures is all a 4-byte float holds.
                "query_embedding": "[" + ",".join(f"{v:.7g}" for v in embedding) + "]",
                "collection": collection,
                "match_count": match_count,
                "candidates": candidates,
                "rrf_k": rrf_k,
                **narrowed,
            },
        )
        return _rows(reply)

    def papers_in_collection(self, collection: str, paper_ids: list[str]) -> list[Row]:
        """Those of these papers that are in this collection AND that this user may see.

        Both halves matter: RLS lets everyone see the demo's papers, so without the collection
        filter a demo paper could be named in a question about your own library.
        The ids must already be known to be UUIDs: they go into the query string.
        """
        query = urlencode(
            {
                "select": "id,title,original_filename,status",
                "collection_id": f"eq.{collection}",
                "id": f"in.({','.join(paper_ids)})",
            }
        )
        return _rows(self._call("GET", f"/rest/v1/papers?{query}"))

    def chunks_with_papers(self, chunk_ids: list[str]) -> list[Row]:
        """The passages and the reference metadata of the papers they belong to."""
        query = urlencode(
            {
                "select": (
                    "id,paper_id,section,page_start,page_end,text,"
                    "papers(id,title,authors,year,journal,volume,issue,page_range,doi,"
                    "publisher,page_count,arxiv_id,metadata_sources)"
                ),
                "id": f"in.({','.join(chunk_ids)})",
            }
        )
        return _rows(self._call("GET", f"/rest/v1/chunks?{query}"))

    # ── paper cards (slice 3.1) ─────────────────────────────────────────────────────────────
    def card_paper(self, user_id: str, paper_id: str) -> Row | None:
        """One paper in the user's own library, with what a card needs; None for anyone else's."""
        query = urlencode(
            {
                "select": "id,title,status,collection_id,collections!inner(owner_id)",
                "collections.owner_id": f"eq.{user_id}",
                "id": f"eq.{paper_id}",
            }
        )
        rows = _rows(self._call("GET", f"/rest/v1/papers?{query}"))
        return rows[0] if rows else None

    def paper_start(self, paper_id: str, count: int) -> list[Row]:
        """The paper's first passages (not end matter), with their text, to choose the lead from."""
        query = urlencode(
            {
                "select": "id,ordinal,section,text,is_reference",
                "paper_id": f"eq.{paper_id}",
                "is_reference": "is.false",
                "order": "ordinal.asc",
                "limit": str(count),
            }
        )
        return _rows(self._call("GET", f"/rest/v1/chunks?{query}"))

    def paper_outline(self, paper_id: str) -> list[Row]:
        """Every passage of the paper as (id, ordinal, section), no text: to tell which are in an
        appendix, by heading."""
        query = urlencode(
            {
                "select": "id,ordinal,section",
                "paper_id": f"eq.{paper_id}",
                "order": "ordinal.asc",
                "limit": "2000",
            }
        )
        return _rows(self._call("GET", f"/rest/v1/chunks?{query}"))

    def save_card(self, row: Row) -> None:
        """Store the paper's card, replacing the one there (one card per paper)."""
        reply = self._call(
            "POST",
            "/rest/v1/paper_cards?on_conflict=paper_id",
            row,
            {"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
        if reply.status not in (200, 201, 204):
            raise SupabaseError(f"the card was not saved: {reply.status}")

    # ── relevance and research gaps (slices 3.2 and 3.3) ────────────────────────────────────
    def topic_text(self, collection: str) -> str | None:
        """What the student wrote they are researching in this topic, or None if nothing."""
        query = urlencode({"select": "research_topic", "id": f"eq.{collection}"})
        rows = _rows(self._call("GET", f"/rest/v1/collections?{query}"))
        text = rows[0].get("research_topic") if rows else None
        return str(text).strip() or None if text else None

    def save_relevance(self, rows: list[Row]) -> None:
        """Store verdicts, replacing each paper's current one (one verdict per paper)."""
        reply = self._call(
            "POST",
            "/rest/v1/relevance?on_conflict=paper_id",
            rows,
            {"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
        if reply.status not in (200, 201, 204):
            raise SupabaseError(f"a relevance verdict was not saved: {reply.status}")

    def save_stated_gaps(self, row: Row) -> None:
        """Store a paper's stated gaps, replacing the earlier ones (one row per paper)."""
        reply = self._call(
            "POST",
            "/rest/v1/stated_gaps?on_conflict=paper_id",
            row,
            {"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
        if reply.status not in (200, 201, 204):
            raise SupabaseError(f"stated gaps were not saved: {reply.status}")

    def stated_gaps_in(self, collection: str) -> list[Row]:
        """The stated gaps of this topic's papers that have any, with each paper's title."""
        query = urlencode(
            {
                "select": "paper_id,items,papers!inner(title,collection_id,status)",
                "papers.collection_id": f"eq.{collection}",
                "papers.status": "eq.ready",
            }
        )
        return _rows(self._call("GET", f"/rest/v1/stated_gaps?{query}"))

    def ready_paper_ids(self, collection: str) -> list[str]:
        """Every ready paper in the topic, sorted: the set a set of ideas is based on."""
        query = urlencode(
            {"select": "id", "collection_id": f"eq.{collection}", "status": "eq.ready"}
        )
        return sorted(str(r["id"]) for r in _rows(self._call("GET", f"/rest/v1/papers?{query}")))

    def save_ideas(self, row: Row) -> None:
        """Store a topic's ideas, replacing the earlier ones (one row per topic)."""
        reply = self._call(
            "POST",
            "/rest/v1/gap_ideas?on_conflict=collection_id",
            row,
            {"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
        if reply.status not in (200, 201, 204):
            raise SupabaseError(f"ideas were not saved: {reply.status}")

    def demo_topic(self, topic: str) -> str | None:
        """This id if it is a published demo topic (D40). It must already be a UUID."""
        query = urlencode(
            {"select": "id", "id": f"eq.{topic}", "is_demo": "is.true", "published": "is.true"}
        )
        rows = _rows(self._call("GET", f"/rest/v1/collections?{query}"))
        return str(rows[0]["id"]) if rows else None

    def demo_answer(self, question: str, collection: str) -> Row | None:
        """A topic's precomputed answer for exactly this question, if there is one (D24c)."""
        query = urlencode(
            {
                "select": "answer,model,prompt_version",
                "collection_id": f"eq.{collection}",
                "question": f"eq.{question}",
                "limit": "1",
            }
        )
        rows = _rows(self._call("GET", f"/rest/v1/demo_answers?{query}"))
        return rows[0] if rows else None

    def save_messages(self, rows: list[Row]) -> None:
        """Store the question and its answer (D23: only for signed-in users, by the caller)."""
        reply = self._call("POST", "/rest/v1/messages", rows, {"Prefer": "return=minimal"})
        if reply.status != 201:
            raise SupabaseError(f"the messages were not saved: {reply.status}")

    # ── storage ─────────────────────────────────────────────────────────────────────────────
    def signed_upload_url(self, path: str) -> str:
        """A one-time URL (two hours) the browser can PUT this one file to."""
        reply = self._call("POST", f"/storage/v1/object/upload/sign/{BUCKET}/{quote(path)}", {})
        relative = _object(reply.body).get("url")
        if reply.status != 200 or not isinstance(relative, str):
            raise SupabaseError(f"storage would not sign an upload: {reply.status}")
        return f"{self._url}/storage/v1{relative}"

    def file_size(self, path: str) -> int | None:
        """The real size of a stored object, as Storage measured it; None if it is not there."""
        reply = self._call("GET", f"/storage/v1/object/info/authenticated/{BUCKET}/{quote(path)}")
        if reply.status == 200:
            size = _object(reply.body).get("size")
            if not isinstance(size, int):
                raise SupabaseError("storage described a file without a size")
            return size
        # Storage answers a missing object with HTTP 400 and "404" in the body.
        if reply.status == 404 or str(_object(reply.body).get("statusCode")) == "404":
            return None
        raise SupabaseError(f"storage would not describe the file: {reply.status}")

    def file_exists(self, path: str) -> bool:
        """Whether the object is stored, as far as this user's token can see."""
        return self.file_size(path) is not None

    def list_files(self, user_id: str) -> list[str]:
        """The paths of every file in the user's own folder."""
        reply = self._call(
            "POST", f"/storage/v1/object/list/{BUCKET}", {"prefix": user_id, "limit": 1000}
        )
        # A folder in the listing has no id; only files are returned here.
        return [f"{user_id}/{entry['name']}" for entry in _rows(reply) if entry.get("id")]

    def remove_files(self, paths: list[str]) -> list[str]:
        """Delete files; returns the paths Storage says it deleted."""
        reply = self._call("DELETE", f"/storage/v1/object/{BUCKET}", {"prefixes": paths})
        return [str(entry["name"]) for entry in _rows(reply)]

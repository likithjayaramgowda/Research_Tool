"""A pretend Supabase for the API's unit tests: records every call and answers from a table.

The real thing (policies, triggers, Storage) is exercised by supabase/tests/isolation/
test_upload_api.py, which runs the same API against a local Supabase.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, urlsplit

from app.supabase import Reply, SupabaseError

URL = "https://example.supabase.co"
ANON_KEY = "anon-public-key"
USER = "11111111-1111-1111-1111-111111111111"
COLLECTION = "22222222-2222-2222-2222-222222222222"


#: The first demo topic (D40), where a stored answer belongs unless it says otherwise.
DEMO_TOPIC = "00000000-0000-0000-0000-0000000000de"


@dataclass
class Call:
    method: str
    path: str
    query: dict[str, str]
    headers: dict[str, str]
    body: Any


@dataclass
class FakeSupabase:
    user: Reply = field(default_factory=lambda: Reply(200, {"id": USER, "is_anonymous": False}))
    collections: list[dict[str, Any]] = field(default_factory=lambda: [{"id": COLLECTION}])
    papers: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    insert: Reply = field(default_factory=lambda: Reply(201))
    sign: Reply = field(
        default_factory=lambda: Reply(200, {"url": "/object/upload/sign/papers/x?token=t"})
    )
    #: Names in the user's Storage folder, and what a removal reports (None: all asked for).
    files: list[str] = field(default_factory=list[str])
    removal: Reply | None = None
    #: What a row delete returns: the deleted rows.
    deleted: Reply = field(default_factory=lambda: Reply(200, [{"id": "deleted"}]))
    #: Storage's answer about whether a file exists.
    info: Reply = field(default_factory=lambda: Reply(200, {"size": 1}))
    #: What the status step returns: the changed rows.
    patched: Reply = field(default_factory=lambda: Reply(200, [{"id": "p"}]))
    #: If set, successive reads of papers answer from here, one list per read.
    paper_reads: list[list[dict[str, Any]]] = field(default_factory=list[list[dict[str, Any]]])
    #: Paths (without query) that fail as if the network had dropped.
    unreachable: set[str] = field(default_factory=set[str])
    #: What record_usage answers.
    usage: Reply = field(default_factory=lambda: Reply(200, 1))
    #: What record_usage answers for a `question` charge, when that should differ from `usage`.
    question_charge: Reply | None = None
    #: What hybrid_search answers (slice 2.3).
    search: Reply = field(default_factory=lambda: Reply(200, []))
    #: A different answer for one search phrase (slice 3.1: each card field has its own).
    search_for: dict[str, Reply] = field(default_factory=dict[str, Reply])
    #: What it answers to the look-up of each named paper's closest passage (slice 2.8), which is
    #: the call with no keyword text. None: the same as `search`.
    nearest: Reply | None = None
    #: Rows of the chunks table, each with an embedded `papers` object, as PostgREST returns them.
    chunk_rows: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    #: Rows of demo_answers.
    demo_answers: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    #: What storing a paper card answers (slice 3.1).
    card_saved: Reply = field(default_factory=lambda: Reply(201))
    #: What storing relevance verdicts, stated gaps and ideas answers (slices 3.2 and 3.3).
    relevance_saved: Reply = field(default_factory=lambda: Reply(201))
    gaps_saved: Reply = field(default_factory=lambda: Reply(201))
    ideas_saved: Reply = field(default_factory=lambda: Reply(201))
    #: Rows of stated_gaps as PostgREST returns them, each with an embedded `papers` object.
    stated_rows: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    #: What storing messages answers.
    saved: Reply = field(default_factory=lambda: Reply(201))
    #: What begin_question answers (slice 2.7): a slot token, or null if one is running.
    slot: Reply = field(default_factory=lambda: Reply(200, "slot-token"))
    calls: list[Call] = field(default_factory=list[Call])
    #: Every call as "METHOD path (kind)", and "CLOSE", in order: for tests of what comes last.
    log: list[str] = field(default_factory=list[str])
    closed: int = 0
    deletion: Reply = field(default_factory=lambda: Reply(204))

    def send(self, method: str, path: str, headers: Mapping[str, str], body: bytes | None) -> Reply:
        parts = urlsplit(path)
        query = {key: values[0] for key, values in parse_qs(parts.query).items()}
        call = Call(method, parts.path, query, dict(headers), json.loads(body) if body else None)
        self.calls.append(call)
        sent: Any = call.body
        kind = f" {sent['kind']}" if isinstance(sent, dict) and "kind" in sent else ""
        self.log.append(f"{method} {parts.path}{kind}")
        if parts.path in self.unreachable:
            raise SupabaseError("unreachable")
        return self.answer(call)

    def answer(self, call: Call) -> Reply:
        match (call.method, call.path):
            case ("GET", "/auth/v1/user"):
                return self.user
            case ("POST", "/rest/v1/rpc/record_usage"):
                if call.body["kind"] == "question" and self.question_charge is not None:
                    return self.question_charge
                return self.usage
            case ("POST", "/rest/v1/rpc/request_account_deletion"):
                return self.deletion
            case ("POST", "/rest/v1/rpc/begin_question"):
                return self.slot
            case ("POST", "/rest/v1/rpc/end_question"):
                return Reply(200, True)
            case ("POST", "/rest/v1/rpc/hybrid_search"):
                if call.body["query_text"] == "" and self.nearest is not None:
                    return self.nearest
                return self.search_for.get(call.body["query_text"], self.search)
            case ("GET", "/rest/v1/chunks") if "paper_id" in call.query:
                # A paper's passages in reading order (slice 3.1): its start with text (not end
                # matter), or its outline (id, ordinal, section) with no text.
                paper = call.query["paper_id"].removeprefix("eq.")
                mine = [
                    {**r, "ordinal": r.get("ordinal", number)}
                    for number, r in enumerate(self.chunk_rows)
                    if r["paper_id"] == paper
                ]
                mine.sort(key=lambda r: r["ordinal"])
                if "text" not in call.query["select"]:
                    return Reply(
                        200, [{k: r.get(k) for k in ("id", "ordinal", "section")} for r in mine]
                    )
                start = [r for r in mine if not r.get("is_reference")]
                keys = ("id", "ordinal", "section", "text", "is_reference")
                return Reply(
                    200,
                    [{k: r.get(k) for k in keys} for r in start[: int(call.query["limit"])]],
                )
            case ("POST", "/rest/v1/paper_cards"):
                return self.card_saved
            case ("POST", "/rest/v1/relevance"):
                return self.relevance_saved
            case ("POST", "/rest/v1/stated_gaps"):
                return self.gaps_saved
            case ("POST", "/rest/v1/gap_ideas"):
                return self.ideas_saved
            case ("GET", "/rest/v1/stated_gaps"):
                return Reply(200, self.stated_rows)
            case ("GET", "/rest/v1/chunks"):
                wanted = call.query["id"].removeprefix("in.(").removesuffix(")").split(",")
                return Reply(200, [r for r in self.chunk_rows if r["id"] in wanted])
            case ("GET", "/rest/v1/demo_answers"):
                asked = call.query["question"].removeprefix("eq.")
                topic = call.query["collection_id"].removeprefix("eq.")
                return Reply(
                    200,
                    [
                        r
                        for r in self.demo_answers
                        if r["question"] == asked and r.get("collection_id", DEMO_TOPIC) == topic
                    ],
                )
            case ("POST", "/rest/v1/messages"):
                return self.saved
            case ("GET", "/rest/v1/collections"):
                # Filtered as PostgREST would: only by what was asked, so a test notices if
                # the API forgets one of the filters.
                rows = self.collections
                if "id" in call.query:
                    rows = [r for r in rows if call.query["id"] == f"eq.{r['id']}"]
                for flag in ("is_demo", "published"):
                    if flag in call.query:
                        rows = [r for r in rows if r.get(flag)]
                if "owner_id" in call.query:
                    rows = [r for r in rows if not r.get("is_demo")]
                return Reply(200, rows)
            case ("POST", "/rest/v1/collections"):
                return Reply(201, [{"id": COLLECTION}])
            case ("GET", "/rest/v1/papers") if call.query.get("select", "").startswith(
                "id,title,status,collection_id"
            ):
                # A card's paper: the user's own, by id (slice 3.1).
                wanted_id = call.query["id"].removeprefix("eq.")
                return Reply(200, [r for r in self.papers if r["id"] == wanted_id])
            case ("GET", "/rest/v1/papers") if "title" in call.query.get("select", ""):
                # The @-mention check: filtered as PostgREST would, so a test notices if the
                # API stops asking for one collection only.
                wanted = call.query["id"].removeprefix("in.(").removesuffix(")").split(",")
                collection = call.query.get("collection_id", "").removeprefix("eq.")
                return Reply(
                    200,
                    [
                        r
                        for r in self.papers
                        if r["id"] in wanted
                        and (not collection or r["collection_id"] == collection)
                    ],
                )
            case ("GET", "/rest/v1/papers"):
                return Reply(200, self.paper_reads.pop(0) if self.paper_reads else self.papers)
            case ("PATCH", "/rest/v1/papers"):
                return self.patched
            case ("GET", path) if path.startswith("/storage/v1/object/info/"):
                return self.info
            case ("POST", "/rest/v1/papers"):
                return self.insert
            case ("DELETE", "/rest/v1/papers"):
                return self.deleted
            case ("POST", "/storage/v1/object/list/papers"):
                return Reply(200, [{"name": name, "id": "i"} for name in self.files])
            case ("DELETE", "/storage/v1/object/papers"):
                return self.removal or Reply(200, [{"name": p} for p in call.body["prefixes"]])
            case ("POST", path) if path.startswith("/storage/v1/object/upload/sign/"):
                return self.sign
            case _:
                raise AssertionError(f"unexpected call {call.method} {call.path}")

    def made(self, method: str, path: str) -> list[Call]:
        return [c for c in self.calls if c.method == method and c.path.startswith(path)]

    def close(self) -> None:
        self.closed += 1
        self.log.append("CLOSE")

"""The demo library's only writer (D31): add its papers, read for answers, publish the answers.

Everything here needs the service-role key, which only the worker holds (D22). Nothing is
automatic: the owner runs each step by hand (`modal run`, see app.py and docs/deploy.md).

Several demo topics (D40): each is a collection with a slug (`rag`, `exoplanets`, ...). Every step
takes the topic's collection id, found by slug with `topic_id`. A paper on the list belongs to the
topic named in its `topic` field, `rag` if it names none.

* `add_paper` puts one listed PDF into a demo topic and processes it with the same
  pipeline as any upload. Only a file whose SHA-256 is on the list is accepted, so no wrong
  file can end up in a library everyone reads. Its title becomes the one on the list (arXiv's).
* `search` returns what the question API would find in the demo, so a suggested answer can be
  prepared from it.
* `publish` replaces ONE topic's precomputed answers, after checking every citation points at a
  passage of a ready paper in that same topic.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, NotRequired, TypedDict, cast
from urllib.parse import quote

import httpx2

from litlens_core.answer.settings import (
    MENTION_CANDIDATES,
    NEAREST_CANDIDATES,
    places_in_all,
    places_per_paper,
)
from litlens_worker.embedder import Embedder
from litlens_worker.store import BUCKET, DEMO_COLLECTION_ID, Row, Store, StoreError

if TYPE_CHECKING:
    from litlens_worker.pipeline import Pipeline

#: The columns the question API reads (api/app/supabase.py), plus what `publish` checks.
CHUNK_COLUMNS = (
    "id,paper_id,section,page_start,page_end,text,"
    "papers(id,title,authors,year,journal,volume,issue,page_range,doi,"
    "publisher,page_count,arxiv_id,metadata_sources,collection_id,status)"
)
MAX_QUESTION_CHARS = 500


class DemoPaper(TypedDict):
    """One line of apps/web/src/lib/demo/papers.json."""

    arxiv_id: str
    version: str
    title: str
    licence_url: str
    sha256: str
    #: The demo topic's slug. Left out for the first topic, `rag`.
    topic: NotRequired[str]


class DemoAnswer(TypedDict):
    question: str
    #: [{"id": "s1", "text": "...", "citations": ["<chunk id>", ...]}, ...]
    answer: list[Row]
    model: str
    prompt_version: str
    #: When the answer was generated, ISO 8601.
    created_at: str


class DemoRefusedError(Exception):
    pass


#: The topic a listed paper belongs to when it names none.
FIRST_TOPIC = "rag"


def topic_of(entry: DemoPaper) -> str:
    return entry.get("topic", FIRST_TOPIC)


def paper_id(arxiv_id: str) -> str:
    """The same id every run, so running again finds the same paper instead of adding another."""
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"https://arxiv.org/abs/{arxiv_id}"))


def _ok(response: httpx2.Response, doing: str) -> object:
    if not response.is_success:
        raise StoreError(f"{doing}: status {response.status_code}")
    return response.json() if response.content else None


@dataclass
class DemoStore:
    http: httpx2.Client

    def upload(self, path: str, data: bytes) -> None:
        response = self.http.post(
            f"/storage/v1/object/{BUCKET}/{quote(path)}",
            content=data,
            headers={"Content-Type": "application/pdf", "x-upsert": "true"},
        )
        _ok(response, "storing the demo file")

    def insert_paper(self, row: Row) -> None:
        _ok(self.http.post("/rest/v1/papers", json=row), "adding the demo paper")

    def topic_id(self, slug: str) -> str:
        """The collection id of a demo topic. Unknown, or not a demo, is an error."""
        response = self.http.get(
            "/rest/v1/collections",
            params={"select": "id", "slug": f"eq.{slug}", "is_demo": "is.true"},
        )
        rows = cast(list[Row], _ok(response, "finding the demo topic"))
        if not rows:
            raise DemoRefusedError(f"there is no demo topic called {slug!r}")
        return str(rows[0]["id"])

    def hybrid_search(
        self,
        text: str,
        vector: Sequence[float],
        collection: str,
        match_count: int,
        candidates: int,
        rrf_k: int,
        only_papers: Sequence[str] | None = None,
        per_paper: int | None = None,
    ) -> list[Row]:
        """The same search the question API runs; `only_papers` is an @-mention (D37)."""
        narrowed: Row = (
            {"only_papers": list(only_papers), "per_paper": per_paper} if only_papers else {}
        )
        response = self.http.post(
            "/rest/v1/rpc/hybrid_search",
            json={
                "query_text": text,
                "query_embedding": "[" + ",".join(f"{v:.7g}" for v in vector) + "]",
                "collection": collection,
                "match_count": match_count,
                "candidates": candidates,
                "rrf_k": rrf_k,
                **narrowed,
            },
        )
        return cast(list[Row], _ok(response, "searching the demo"))

    def papers_by_arxiv(self, collection: str, arxiv_ids: Sequence[str]) -> list[Row]:
        """The topic's papers with these arXiv IDs, in the order given. One that is not in the
        topic is an error: a question that names a paper must really have it."""
        response = self.http.get(
            "/rest/v1/papers",
            params={
                "select": "id,title,original_filename,status,arxiv_id",
                "collection_id": f"eq.{collection}",
                "arxiv_id": f"in.({','.join(arxiv_ids)})",
            },
        )
        by_arxiv = {
            str(r["arxiv_id"]): r
            for r in cast(list[Row], _ok(response, "finding the named papers"))
        }
        missing = [a for a in arxiv_ids if a not in by_arxiv]
        if missing:
            raise DemoRefusedError(f"not in this topic: {', '.join(missing)}")
        return [by_arxiv[a] for a in arxiv_ids]

    def chunks(self, chunk_ids: Sequence[str]) -> list[Row]:
        response = self.http.get(
            "/rest/v1/chunks",
            params={"select": CHUNK_COLUMNS, "id": f"in.({','.join(chunk_ids)})"},
        )
        return cast(list[Row], _ok(response, "reading passages"))

    def replace_answers(self, rows: list[Row], collection: str) -> None:
        """Replace one topic's precomputed answers in one transaction: all of the new set, or, if
        any row is refused, all of the old one. The other topics' answers are not touched."""
        response = self.http.post(
            "/rest/v1/rpc/replace_demo_answers", json={"new_answers": rows, "topic": collection}
        )
        _ok(response, "replacing the answers")


def add_paper(
    store: Store,
    demo: DemoStore,
    pipeline: Pipeline,
    entry: DemoPaper,
    data: bytes,
    *,
    again: bool = False,
    collection: str = DEMO_COLLECTION_ID,
) -> Row:
    """One listed paper, from its bytes to ready. Returns what was stored, and any problem.

    A paper that is already ready is left alone unless `again`. Even then the pipeline refuses
    if published answers cite it, and that is reported as a problem.
    """
    if hashlib.sha256(data).hexdigest() != entry["sha256"]:
        raise DemoRefusedError(f"{entry['arxiv_id']}: this is not the listed file")
    found = paper_id(entry["arxiv_id"])
    path = f"demo/{found}.pdf"
    existing = store.paper(found)
    if existing is None:
        demo.upload(path, data)
        demo.insert_paper(
            {
                "id": found,
                "collection_id": collection,
                "storage_path": path,
                "original_filename": f"{entry['arxiv_id']}{entry['version']}.pdf",
                "file_size_bytes": len(data),
                "status": "uploaded",
            }
        )
    stats: Mapping[str, Any] = {}
    problems: list[str] = []
    if existing is None or existing["status"] != "ready" or again:
        outcome = pipeline.process(found)
        stats = outcome.stats
        if outcome.cited_by_demo:
            problems.append("not processed again: published answers cite it")
    row = store.paper(found) or {}
    sources = cast(dict[str, str], row.get("metadata_sources") or {})
    # From the list: arXiv's own title (PDFs often print theirs in capitals, and the PDF's title
    # otherwise wins, D33) and the ID. Demo papers only; the passages are not touched.
    listed = {"title": entry["title"], "arxiv_id": entry["arxiv_id"]}
    changed = {name: value for name, value in listed.items() if row.get(name) != value}
    if row.get("status") == "ready" and changed:
        sources = {**sources, **dict.fromkeys(changed, "arxiv")}
        store.update_paper(found, {**changed, "metadata_sources": sources})
        row = {**row, **changed}
    if row.get("status") != "ready":
        problems.append(f"status is {row.get('status')}")
    problems.extend(
        f"{name} is not from arXiv"
        for name in ("authors", "year")
        if not row.get(name) or sources.get(name) != "arxiv"
    )
    return {
        "arxiv_id": entry["arxiv_id"],
        "paper_id": found,
        "title": row.get("title"),
        "year": row.get("year"),
        "authors": len(cast(list[object], row.get("authors") or [])),
        "chunks": stats.get("chunks"),
        "pages": stats.get("pages"),
        "seconds": stats.get("total_seconds"),
        "problems": problems,
    }


def search(
    demo: DemoStore,
    embedder: Embedder,
    questions: Sequence[str],
    *,
    collection: str = DEMO_COLLECTION_ID,
    match_count: int,
    candidates: int,
    rrf_k: int,
    mentions: Sequence[Sequence[str]] | None = None,
) -> list[Row]:
    """For each question: the vector-and-keyword hits and the passages, as the API would get,
    searching only this topic. Each result also carries the topic's id.

    `mentions[i]` lists the arXiv IDs of the papers question i names with @. With two or more,
    the places are split evenly between them and each one's closest passage is read too, exactly
    as the API does (D37); the result then also carries `papers` and `nearest`.
    """
    results: list[Row] = []
    for number, question in enumerate(questions):
        _, (vector,) = embedder.embed([question], lambda _fraction: None)
        named = list(mentions[number]) if mentions else []
        papers = demo.papers_by_arxiv(collection, named) if named else []
        ids = [str(p["id"]) for p in papers]
        several = len(ids) > 1
        hits = demo.hybrid_search(
            question,
            vector,
            collection,
            places_in_all(match_count, len(ids)),
            MENTION_CANDIDATES if several else candidates,
            rrf_k,
            ids,
            places_per_paper(match_count, len(ids)),
        )
        nearest = (
            demo.hybrid_search("", vector, collection, len(ids), NEAREST_CANDIDATES, rrf_k, ids, 1)
            if several
            else []
        )
        rows = demo.chunks([str(h["chunk_id"]) for h in hits]) if hits else []
        result: Row = {"question": question, "collection": collection, "hits": hits, "chunks": rows}
        if papers:
            result |= {"papers": papers, "nearest": nearest}
        results.append(result)
    return results


def _check_answer(answer: DemoAnswer) -> set[str]:
    """The chunk ids it cites; refused if anything shown would be uncited or empty (D35)."""
    question = answer["question"]
    if not question or question != " ".join(question.split()) or len(question) > MAX_QUESTION_CHARS:
        raise DemoRefusedError(f"not a tidy question: {question!r}")
    if not answer["answer"] or not answer["model"] or not answer["prompt_version"]:
        raise DemoRefusedError(f"incomplete answer: {question!r}")
    cited: set[str] = set()
    for sentence in answer["answer"]:
        citations = cast(list[str], sentence.get("citations") or [])
        if not str(sentence.get("text") or "").strip() or not citations:
            raise DemoRefusedError(f"a sentence without text or citation: {question!r}")
        cited.update(citations)
    return cited


def publish(
    demo: DemoStore, answers: Sequence[DemoAnswer], collection: str = DEMO_COLLECTION_ID
) -> int:
    """Replace this topic's precomputed answers with these, in this order. Checks all before
    writing, and every cited passage must be in a ready paper of THIS topic."""
    cited: set[str] = set()
    for answer in answers:
        cited |= _check_answer(answer)
    if len({a["question"] for a in answers}) != len(answers):
        raise DemoRefusedError("two answers have the same question")
    rows = demo.chunks(sorted(cited)) if cited else []
    usable = {
        str(r["id"])
        for r in rows
        if r["papers"]["collection_id"] == collection and r["papers"]["status"] == "ready"
    }
    if cited - usable:
        raise DemoRefusedError(f"{len(cited - usable)} cited passages are not in the ready topic")
    demo.replace_answers(
        [{"position": position, **answer} for position, answer in enumerate(answers, start=1)],
        collection,
    )
    return len(answers)

"""Prepare, check and publish the demo's precomputed answers (slice 2.6, R11).

Run from the repository root. The Groq key comes from the environment (`.env.local`):

    set -a; . ./.env.local; set +a
    uv run python scripts/demo_answers.py draft              # every question
    uv run python scripts/demo_answers.py draft --only 3,5   # again, after editing those
    uv run python scripts/demo_answers.py publish --approved 1,2,3 --without 3.2

Several demo topics (D40): `--topic exoplanets` (before `draft` or `publish`). The first topic,
`rag`, keeps its files in docs/demo/; every other topic has a folder docs/demo/<slug>/ with its own
questions.json, drafts.json and review-sheet.md. Publishing replaces that topic's answers only.

`draft` writes docs/demo/drafts.json and docs/demo/review-sheet.md. A person reads the sheet:
every sentence next to the full text of the passages it cites. Nothing reaches the site until
`publish`, which sends only the numbers given, less any sentences named by `--without` (their
numbers on the sheet). Taking a sentence out is the only edit there is: nothing is rewritten.

An answer is produced by the API's own `ask()`: the same search, prompt, model chain and checks
as a live question. The only difference is where the passages come from: the worker reads the
demo library (it alone holds the service key, D22) instead of the visitor's session. Nothing is
metered (D24c).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from collections.abc import Callable, Generator, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "api"))

from app import llm, questions  # noqa: E402
from app.session import Caller  # noqa: E402
from app.supabase import Reply, UserSupabase  # noqa: E402
from litlens_core.answer import AnswerSettings  # noqa: E402
from litlens_core.llm import LLMClient, RateLimitedError, Request  # noqa: E402
from litlens_core.llm.types import StreamEvent  # noqa: E402

FOLDER = ROOT / "docs" / "demo"
QUESTIONS = FOLDER / "questions.json"
DRAFTS = FOLDER / "drafts.json"
SHEET = FOLDER / "review-sheet.md"
#: The first demo topic keeps its files where they always were.
FIRST_TOPIC = "rag"


def folder_for(topic: str) -> Path | None:
    """Where a topic's questions, drafts and review sheet live; None for the first topic."""
    return None if topic == FIRST_TOPIC else FOLDER / topic


Row = dict[str, Any]
log = logging.getLogger("litlens.demo")


@dataclass
class Found:
    """What the worker returned for one question, standing in for the visitor's database."""

    hits: list[Row]
    chunks: list[Row]
    #: The papers named with @ (rows as the API reads them), and each one's closest passage.
    papers: list[Row] = field(default_factory=list[Row])
    nearest: list[Row] = field(default_factory=list[Row])

    def papers_in_collection(self, collection: str, paper_ids: list[str]) -> list[Row]:
        return [p for p in self.papers if str(p["id"]) in paper_ids]

    def demo_answer(self, question: str, collection: str) -> Row | None:
        return None  # always ask the model: this is how the stored answer is made

    def demo_topic(self, topic: str) -> str:
        return topic  # the worker found the passages in this topic already

    def record_usage(self, kind: str, amount: int = 1) -> Reply:
        return Reply(200, 0)  # demo answers bypass metering (D24c)

    def begin_question(self) -> str | None:
        return "drafting"  # the owner's script: one question at a time by construction

    def end_question(self, token: str) -> None:
        pass

    def hybrid_search(self, text: str, *_: object) -> list[Row]:
        # The API asks twice about named papers: with the words, and, with none, for each
        # paper's closest passage in meaning.
        return self.hits if text else self.nearest

    def chunks_with_papers(self, chunk_ids: list[str]) -> list[Row]:
        return [row for row in self.chunks if str(row["id"]) in set(chunk_ids)]


class NoEmbedder:
    """The worker already embedded the question to search with."""

    def embed(self, token: str, text: str) -> list[float]:
        return []


@dataclass
class Limits:
    """Every real 429 and every wait, so D36's 20 s wait can be seen to work (or not)."""

    events: list[str] = field(default_factory=list[str])

    def note(self, text: str) -> None:
        stamped = f"{datetime.now(UTC):%H:%M:%S} UTC  {text}"
        self.events.append(stamped)
        log.warning(stamped)

    def watch(self, client: LLMClient) -> LLMClient:
        stream = client.provider.stream
        sleep = client.sleep

        def watched_stream(request: Request) -> Iterator[StreamEvent]:
            try:
                yield from stream(request)
            except RateLimitedError as error:
                kind = "daily" if error.daily else "per-minute"
                self.note(f"429 {kind} from {request.model}, retry-after {error.retry_after} s")
                raise

        def watched_sleep(seconds: float) -> None:
            self.note(f"every model refused; waiting {seconds:.1f} s")
            sleep(seconds)

        client.provider.stream = watched_stream  # type: ignore[method-assign]
        client.sleep = watched_sleep
        return client


def answer_one(
    question: str,
    found: Found,
    client: LLMClient,
    settings: AnswerSettings,
    topic_id: str | None = None,
    paper_ids: list[str] | None = None,
) -> tuple[Row, int]:
    """The API's final answer payload for this question, and how many passages were sent."""
    caller = Caller("demo-precompute", True, "", cast(UserSupabase, found))
    services = questions.Services(NoEmbedder(), lambda: client, settings)
    request = questions.QuestionRequest(
        question=question, scope="demo", topic_id=topic_id, paper_ids=paper_ids or []
    )
    events = list(questions.ask(caller, request, services))
    final = next(e for e in events if e["type"] in ("final", "error"))
    if final["type"] == "error":
        raise RuntimeError(f"the stream broke: {final.get('code')}")
    payload = cast(Row, final["answer"])
    return payload, int(payload.get("sources_sent") or 0)


def questions_in(entries: Sequence[str | Row]) -> tuple[list[str], list[list[str]]]:
    """The questions and, for each, the arXiv IDs of the papers it names with @ (maybe none).

    An entry is the question's words, or `{"question": ..., "papers": ["2507.00933", ...]}`.
    """
    asked: list[str] = []
    named: list[list[str]] = []
    for entry in entries:
        if isinstance(entry, str):
            asked.append(entry)
            named.append([])
        else:
            asked.append(str(entry["question"]))
            named.append([str(a) for a in entry.get("papers", [])])
    return asked, named


def draft_of(number: int, payload: Row, when: datetime) -> Row:
    """What is kept of an answer: enough to review it and, if approved, to publish it."""
    return {
        "number": number,
        "question": payload["question"],
        "status": payload["status"],
        "answer": [
            {"id": s["id"], "text": s["text"], "citations": s["citations"]}
            for s in payload["sentences"]
        ],
        "model": payload["model"],
        "prompt_version": payload["prompt_version"],
        "created_at": when.isoformat(timespec="seconds"),
        "removed": payload["removed"],
        # Never published (D35: demo answers show no note); here for the reviewer only.
        "not_covered": payload["not_covered"],
        "sources": payload["sources"],
        "papers": [{"id": p["id"], "title": p["title"]} for p in payload["papers"]],
        "usage": payload["usage"],
    }


def review_sheet(drafts: Sequence[Row]) -> str:
    """Every sentence next to the full text of each passage it cites."""
    lines = [
        "# Demo answers: review sheet",
        "",
        "For each answer: **approve**, **edit the question** (it is then answered again) or",
        "**drop**. Check that each passage says what its sentence says, including the details.",
        "Passages are quoted from CC BY 4.0 papers listed in `apps/web/src/lib/demo/papers.json`.",
    ]
    for item in drafts:
        titles = {p["id"]: p["title"] for p in item["papers"]}
        passages = {s["chunk_id"]: s for s in item["sources"]}
        lines += ["", "---", "", f"## {item['number']}. {item['question']}", ""]
        lines.append(
            f"Status: {item['status']}. Model: {item['model']}. Prompt: {item['prompt_version']}. "
            f"Generated: {item['created_at']}. Sentences removed by the checks: {item['removed']}."
        )
        if item["not_covered"]:
            lines.append(f"Model's note (not published): {item['not_covered']}")
        if not item["answer"]:
            lines += ["", "**No answer to publish.**"]
        for position, sentence in enumerate(item["answer"], start=1):
            lines += ["", f"### Sentence {item['number']}.{position}", "", f"> {sentence['text']}"]
            for chunk_id in sentence["citations"]:
                passage = passages[chunk_id]
                first, last = passage["page_start"], passage["page_end"]
                pages = f"p. {first}" if first == last else f"pp. {first}-{last}"
                section = passage["section"] or "no section heading"
                lines += [
                    "",
                    f"**{titles.get(passage['paper_id'], 'Unknown paper')}**, {section}, {pages}",
                    "",
                    "```text",
                    passage["text"],
                    "```",
                ]
    return "\n".join(lines) + "\n"


def approved_answers(
    drafts: Sequence[Row], numbers: Sequence[int], without: Sequence[str] = ()
) -> list[Row]:
    """The approved drafts, in the order given, shaped for the worker's `publish`.

    `without` names sentences to leave out, as the sheet numbers them ("3.6"). A name that
    matches nothing approved stops everything: a typo must not publish the sentence it meant.
    """
    by_number = {d["number"]: d for d in drafts}
    unused = set(without)
    chosen: list[Row] = []
    for number in numbers:
        item = by_number.get(number)
        if item is None or item["status"] != "answered":
            raise SystemExit(f"question {number} has no answer to publish")
        kept: list[Row] = []
        for position, sentence in enumerate(item["answer"], start=1):
            name = f"{number}.{position}"
            if name in without:
                unused.discard(name)
            else:
                kept.append(sentence)
        if not kept:
            raise SystemExit(f"question {number} would have no sentence left")
        stored = {key: item[key] for key in ("question", "model", "prompt_version", "created_at")}
        chosen.append({**stored, "answer": kept})
    if unused:
        raise SystemExit(f"no approved sentence is numbered {', '.join(sorted(unused))}")
    return chosen


def names_of(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def numbers_of(text: str) -> list[int]:
    return [int(part) for part in names_of(text)]


@contextmanager
def worker() -> Generator[Any]:
    """The Modal app, running for as long as the block does."""
    from litlens_worker import app as modal_app

    with modal_app.app.run():
        yield modal_app


def draft(
    only: Sequence[int],
    search: Callable[[list[str], list[list[str]]], list[Row]],
    client: LLMClient,
    settings: AnswerSettings,
    limits: Limits,
    pause: Callable[[float], None] = time.sleep,
    folder: Path | None = None,
) -> list[Row]:
    questions_file, drafts_file, sheet_file = (
        (QUESTIONS, DRAFTS, SHEET)
        if folder is None
        else (folder / "questions.json", folder / "drafts.json", folder / "review-sheet.md")
    )
    asked, named = questions_in(json.loads(questions_file.read_text()))
    wanted = list(only) or list(range(1, len(asked) + 1))
    kept: dict[int, Row] = {}
    if only and drafts_file.exists():
        kept = {d["number"]: d for d in json.loads(drafts_file.read_text())}
    results = search([asked[n - 1] for n in wanted], [named[n - 1] for n in wanted])
    for number, result in zip(wanted, results, strict=True):
        found = Found(
            result["hits"], result["chunks"], result.get("papers", []), result.get("nearest", [])
        )
        paper_ids = [str(p["id"]) for p in found.papers]
        question = asked[number - 1]
        topic_id = cast(str | None, result.get("collection"))
        try:
            payload, sent = answer_one(question, found, client, settings, topic_id, paper_ids)
        except HTTPException as refusal:
            # Refused even after the in-request wait: wait out the minute once and say so.
            limits.note(f"question {number} refused: {refusal.detail}; trying again in 60 s")
            pause(60)
            payload, sent = answer_one(question, found, client, settings, topic_id, paper_ids)
        kept[number] = draft_of(number, payload, datetime.now(UTC))
        used = cast(Row, payload["usage"] or {})
        print(
            f"{number}. {payload['status']}: {len(payload['sentences'])} sentences, "
            f"{payload['removed']} removed, {len(payload['papers'])} papers cited, "
            f"{sent} passages sent, {used.get('input_tokens')} in "
            f"{used.get('output_tokens')} out, {payload['model']}",
            flush=True,
        )
    drafts = [kept[n] for n in sorted(kept)]
    drafts_file.write_text(json.dumps(drafts, indent=2, ensure_ascii=False) + "\n")
    sheet_file.write_text(review_sheet(drafts))
    return drafts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Draft or publish the demo answers.")
    parser.add_argument("--topic", default=FIRST_TOPIC, help="the demo topic's slug")
    steps = parser.add_subparsers(dest="step", required=True)
    steps.add_parser("draft").add_argument("--only", type=numbers_of, default=[])
    publishing = steps.add_parser("publish")
    publishing.add_argument("--approved", type=numbers_of, required=True)
    publishing.add_argument("--without", type=names_of, default=[])
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    folder = folder_for(args.topic)

    if args.step == "publish":
        drafts_file = DRAFTS if folder is None else folder / "drafts.json"
        answers = approved_answers(json.loads(drafts_file.read_text()), args.approved, args.without)
        with worker() as modal_app:
            published = modal_app.publish_demo_answers.remote(answers, args.topic)
            print(f"published {published} answers to the topic {args.topic}")
        return 0

    client = llm.build_client(os.environ)
    if client is None:
        raise SystemExit("GROQ_API_KEY is not set")
    settings = AnswerSettings.from_environ(os.environ)
    limits = Limits()
    with worker() as modal_app:

        def search(asked: list[str], mentions: list[list[str]]) -> list[Row]:
            return modal_app.demo_search.remote(
                asked, settings.top_n, settings.candidates, settings.rrf_k, args.topic, mentions
            )

        draft(args.only, search, limits.watch(client), settings, limits, folder=folder)
    print(f"limits hit: {len(limits.events)}")
    for event in limits.events:
        print(f"  {event}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

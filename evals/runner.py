"""Ask the golden questions through the API's own code, and keep what came back.

`questions.ask` and `questions.find_evidence` are the production functions: same search, same
prompt, same model chain, same checks and refusals. Only the edges differ: the database is the
local copy of the demo papers, nothing is charged, and question vectors come from a cache.

Two things the production path does not need are added here:

* pacing, so a long run stays under Groq's tokens-a-minute limit instead of hitting it;
* noting which model was asked, because a refusal's payload does not say (open item 21).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, cast

from fastapi import HTTPException

from app import questions
from app.session import Caller
from app.supabase import Reply, Send, UserSupabase
from corpus import ANY_WORD_FUNCTION, holds
from golden import Item
from litlens_core.answer import AnswerSettings
from litlens_core.llm import GROQ_MODELS, LLMClient, Provider, Request
from litlens_core.llm.types import Completion, StreamEvent

Row = dict[str, Any]
BIG, SMALL, QWEN = GROQ_MODELS
#: Tokens a minute each model is paced to. Groq allows 8,000 (qwen: 7,000 of input).
TOKENS_A_MINUTE = 6_500
#: Most tokens one run may use on any one model: half of its day, because the live site has the
#: same quota (owner's rule, 2026-12-11).
MAX_TOKENS_A_RUN = 100_000
#: Room a question needs. A run stops before starting one that could take it over its cap.
TOKENS_A_QUESTION = 6_000
#: Tries for a question refused because every model was busy for the minute.
BUSY_TRIES = 3


@dataclass(frozen=True)
class Config:
    name: str
    #: The only model asked. No fallback: a run that switched model partway would compare
    #: two things at once, so it stops instead and carries on later.
    model: str = BIG
    top_n: int = 10
    min_similarity: float = 0.85
    #: "all": the keyword half needs every word (production today). "any": one is enough.
    keyword: str = "all"

    def settings(self) -> AnswerSettings:
        return AnswerSettings(min_similarity=self.min_similarity, top_n=self.top_n)


CONFIGS = {
    c.name: c
    for c in (
        Config("baseline"),
        Config("20b-first", model=SMALL),
        Config("top5", top_n=5),
        Config("any-word", keyword="any"),
        Config("threshold-084", min_similarity=0.84),
    )
}


class OutOfQuotaError(Exception):
    """The model is out for the day: stop, and run again later (finished questions are kept)."""


@dataclass
class Pacer:
    """After a call that used N tokens, its model rests long enough to earn them back."""

    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    a_minute: int = TOKENS_A_MINUTE
    ready: dict[str, float] = field(default_factory=dict[str, float])
    #: Tokens each model has used in this run.
    used: dict[str, int] = field(default_factory=dict[str, int])

    def wait(self, model: str) -> None:
        delay = self.ready.get(model, 0.0) - self.clock()
        if delay > 0:
            self.sleep(delay)

    def spent(self, model: str, tokens: int) -> None:
        self.used[model] = self.used.get(model, 0) + tokens
        start = max(self.clock(), self.ready.get(model, 0.0))
        self.ready[model] = start + tokens / self.a_minute * 60


@dataclass
class Noting:
    """A provider that remembers which model it was last asked for."""

    inner: Provider
    last: str | None = None

    def complete(self, request: Request) -> Completion:
        self.last = request.model
        return self.inner.complete(request)

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        self.last = request.model
        yield from self.inner.stream(request)


class EvalDb(UserSupabase):
    """The local demo library as the API sees it, with nothing metered and no stored answers."""

    def __init__(self, url: str, key: str, send: Send, keyword: str = "all") -> None:
        super().__init__(url, key, key, send)
        self._keyword = keyword

    def _call(
        self,
        method: str,
        path: str,
        json_body: object = None,
        headers: Mapping[str, str] | None = None,
    ) -> Reply:
        if self._keyword == "any" and path == "/rest/v1/rpc/hybrid_search":
            path = f"/rest/v1/rpc/{ANY_WORD_FUNCTION}"
        return super()._call(method, path, json_body, headers)

    def record_usage(self, kind: str, amount: int = 1) -> Reply:
        return Reply(200, 0)

    def begin_question(self) -> str | None:
        return "eval"

    def end_question(self, token: str) -> None:
        pass

    def demo_answer(self, question: str, collection: str) -> Row | None:
        return None  # always ask the model


@dataclass
class Cached:
    """Question vectors made earlier on the hosted embedder."""

    vectors: Mapping[str, list[float]]

    def embed(self, token: str, text: str) -> list[float]:
        if text not in self.vectors:
            raise RuntimeError(f"no vector for {text!r}: run `evals/cli.py vectors` first")
        return self.vectors[text]


def caller(db: UserSupabase) -> Caller:
    return Caller("eval", True, "", db)


# ── retrieval ───────────────────────────────────────────────────────────────────────────────
def retrieve(item: Item, db: UserSupabase, svc: questions.Services, ids: Mapping[str, str]) -> Row:
    """What the search returns for this question: which gold passages, and how close the best is."""
    who = caller(db)
    named = [ids[key] for key in item.mentions]
    papers = questions.mentioned_papers(who, "demo", named)
    evidence = questions.find_evidence(who, item.question, "demo", svc, papers)
    assert evidence is not None  # the demo collection always exists
    found = [
        any(s.paper_id == ids[g.paper] and holds(s.text, g) for s in evidence.sources)
        for g in item.golds
    ]
    return {"found": found, "best_similarity": evidence.best_similarity}


# ── answers ─────────────────────────────────────────────────────────────────────────────────
def record(item: Item, payload: Row, model: str | None, first_delta_s: float | None) -> Row:
    """What is kept of one answer: enough to score it and for a person to check the scoring."""
    numbers = {str(s["chunk_id"]): n for n, s in enumerate(payload["sources"], start=1)}
    timing = cast(Row, payload.get("timing") or {})
    return {
        "id": item.id,
        "question": item.question,
        "status": payload["status"],
        "sentences": [
            {"text": s["text"], "cites": [numbers[str(c)] for c in s["citations"]]}
            for s in payload["sentences"]
        ],
        "passages": {str(numbers[str(s["chunk_id"])]): s["text"] for s in payload["sources"]},
        "removed": payload["removed"],
        "not_covered": payload["not_covered"],
        "sources_sent": payload["sources_sent"],
        # None when the search refused and no model was asked.
        "model": model if payload["sources_sent"] else None,
        "prompt_version": payload["prompt_version"],
        "usage": payload["usage"],
        "first_delta_s": first_delta_s,
        "model_first_token_s": timing.get("first_token_s"),
    }


def answer(
    item: Item,
    db: UserSupabase,
    svc: questions.Services,
    ids: Mapping[str, str],
    noting: Noting,
    pacer: Pacer,
    model: str,
) -> Row:
    """One question, answered as production would, after waiting for the first model's turn."""
    request = questions.QuestionRequest(
        question=item.question, scope="demo", paper_ids=[ids[k] for k in item.mentions]
    )
    for attempt in range(BUSY_TRIES):
        pacer.wait(model)
        noting.last = None
        started = svc.clock()
        first_delta: float | None = None
        payload: Row | None = None
        try:
            for event in questions.ask(caller(db), request, svc):
                if event["type"] == "delta" and first_delta is None:
                    first_delta = svc.clock() - started
                elif event["type"] == "final":
                    payload = cast(Row, event["answer"])
                elif event["type"] == "error":
                    raise RuntimeError(f"{item.id}: the stream broke ({event.get('code')})")
        except HTTPException as refusal:
            code = cast(Row, refusal.detail).get("code")
            if code == "provider_exhausted":
                raise OutOfQuotaError(item.id) from refusal
            if code != "provider_busy" or attempt == BUSY_TRIES - 1:
                raise
            pacer.sleep(60)
            continue
        assert payload is not None
        used = cast(Row, payload.get("usage") or {})
        if noting.last:
            pacer.spent(noting.last, used.get("input_tokens", 0) + used.get("output_tokens", 0))
        return record(item, payload, noting.last, first_delta)
    raise AssertionError("unreachable")


def client_for(provider: Provider, model: str) -> tuple[LLMClient, Noting]:
    """A client with a chain of one, so a limit stops the run instead of changing the model."""
    noting = Noting(provider)
    return LLMClient(noting, [model]), noting

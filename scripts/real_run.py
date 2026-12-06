"""Opt-in end-to-end run of the question flow with real papers, real embeddings and real Groq.

Nothing in CI calls this: CI uses a scripted model (ADR 0021). It exists to measure what the fakes
cannot: how long the first word takes, how many tokens a question really costs, how many of the
ten passages an answer really cites, and where the similarity threshold should start.

Three steps, each its own subcommand. The first two touch ONLY the local Supabase (they refuse any
other host); the third can also be pointed at a deployed site with a session token.

  1. Put real PDFs in the local library of a new test student, and process them with the worker:

       uv run python scripts/real_run.py prepare --pdfs <folder of PDFs> --state <file>

  2. Print the best meaning-similarity of each question (no model, no quota), to choose the
     refusal threshold. It uses the local service-role key, read from `supabase status`:

       uv run python scripts/real_run.py calibrate --state <file>

  3. Ask the questions for real. Needs the API running (with GROQ_API_KEY in ITS environment) and
     spends real Groq tokens. Each signed-in student may ask 10 a day:

       uv run uvicorn app.main:app --app-dir api
       uv run python scripts/real_run.py ask --state <file> [--max 7]

     Against a deployed site (the person whose token it is runs this; the token is a password for
     about an hour, so it is read from the environment and never printed):

       LITLENS_SITE=https://<site> LITLENS_TOKEN=<access token> LITLENS_SCOPE=library \\
         uv run python scripts/real_run.py ask --max 3
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import httpx2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "supabase" / "tests" / "isolation"))

import ids  # noqa: E402
from supa import (  # noqa: E402
    Session,
    assert_local_target,
    load_settings,
    sign_in_with_password,
    sign_up_with_password,
)

#: What the questions are about: five open-access arXiv papers on retrieval-augmented generation
#: and its evaluation (Lewis et al. 2020, RAGAS, ARES, Lost in the Middle, Self-RAG).
ANSWERABLE = [
    "What are the two components of the RAG model of Lewis et al., and how are they combined?",
    "Which metrics does RAGAS use to evaluate a retrieval augmented generation pipeline?",
    "How does ARES use prediction-powered inference?",
    "How does the position of relevant information in the context affect language model accuracy?",
    "What are reflection tokens in Self-RAG, and what do they do?",
    "How does ARES generate synthetic data to train its judges?",
    "How is faithfulness computed in RAGAS?",
    "Which datasets did the original RAG paper evaluate on for open-domain question answering?",
]
#: Off-topic: nothing in any paper is close.
UNANSWERABLE_FAR = [
    "What is the boiling point of water at sea level?",
    "Who won the 2018 FIFA World Cup?",
    "What are the common side effects of ibuprofen?",
    "How do I bake sourdough bread?",
]
#: On-topic but not in these papers: the hard case for a similarity threshold.
UNANSWERABLE_NEAR = [
    "How does GraphRAG use community detection to summarise a corpus?",
    "What hardware was used to train GPT-4?",
    "What is the capital of France?",
    "How much did the authors pay for annotators on the ARES dataset?",
]
PASSWORD = ids.PASSWORD


@dataclass
class Target:
    api: str
    token: str
    scope: str


def api_url() -> str:
    return os.environ.get("LITLENS_SITE", "http://127.0.0.1:8000").rstrip("/")


def load_state(path: str) -> dict[str, str]:
    return cast(dict[str, str], json.loads(Path(path).read_text()))


# ── step 1: prepare ─────────────────────────────────────────────────────────────────────────
def prepare(args: argparse.Namespace) -> int:
    from litlens_worker.build import build_pipeline, parsers
    from litlens_worker.jobs import drain
    from litlens_worker.local import local_target

    settings = load_settings({})
    assert_local_target(settings.url)
    email = f"real-{uuid.uuid4().hex[:10]}@litlens.test"
    token = sign_up_with_password(settings, email, PASSWORD)
    session = Session(settings, token)
    headers = {"Authorization": f"Bearer {token}"}
    http = httpx2.Client(base_url=api_url(), timeout=60)

    pdfs = sorted(Path(args.pdfs).glob("*.pdf"))
    for pdf in pdfs:
        data = pdf.read_bytes()
        body = {"file_name": pdf.name, "size": len(data), "content_type": "application/pdf"}
        intent = http.post("/api/v1/uploads/intent", json=body, headers=headers)
        intent.raise_for_status()
        assert session.put_signed(intent.json()["upload_url"], data) == 200
        http.post(
            f"/api/v1/uploads/{intent.json()['paper_id']}/complete", headers=headers
        ).raise_for_status()
        print(f"uploaded {pdf.name}", flush=True)

    url, key = local_target()
    store, pipeline = build_pipeline(url, key, parsers(args.parser, None))
    started = time.monotonic()
    done = drain(store, pipeline, budget_seconds=3600)
    for outcome in done.outcomes:
        print(json.dumps({"result": outcome.result, **outcome.stats}), flush=True)
    print(f"processed {len(done.outcomes)} papers in {time.monotonic() - started:.0f} s")
    Path(args.state).write_text(json.dumps({"email": email}))
    return 0


# ── step 2: calibrate ───────────────────────────────────────────────────────────────────────
def calibrate(args: argparse.Namespace) -> int:
    from litlens_worker.embedder import EdgeEmbedder
    from litlens_worker.local import local_target
    from litlens_worker.store import client

    url, key = local_target()
    settings = load_settings({})
    assert_local_target(settings.url)
    state = load_state(args.state)
    student = Session(settings, sign_in_with_password(settings, state["email"], PASSWORD))
    # The student can also READ the demo collection, so pick the one that is theirs.
    mine = [r for r in student.select("collections").rows if r.get("owner_id")]
    collection = str(mine[0]["id"])
    embed = EdgeEmbedder(client(url, key))
    service = httpx2.Client(
        base_url=url,
        headers={"apikey": key, "Authorization": f"Bearer {key}"},
        timeout=60,
    )
    groups = {
        "answerable": ANSWERABLE,
        "unanswerable (far)": UNANSWERABLE_FAR,
        "unanswerable (near)": UNANSWERABLE_NEAR,
    }
    rows: list[tuple[str, float | None, str]] = []
    for group, questions in groups.items():
        for question in questions:
            _, (vector,) = embed.embed([question], lambda _p: None)
            reply = service.post(
                "/rest/v1/rpc/hybrid_search",
                json={
                    "query_text": question,
                    "query_embedding": "[" + ",".join(f"{v:.7g}" for v in vector) + "]",
                    "collection": collection,
                },
            )
            reply.raise_for_status()
            found = cast(list[dict[str, Any]], reply.json())
            sims = [r["meaning_similarity"] for r in found if r["meaning_similarity"] is not None]
            rows.append((group, max(sims) if sims else None, question))
    for group, best, question in rows:
        shown = "none" if best is None else f"{best:.3f}"
        print(f"{group:22} {shown:>6}  {question}")
    for group in groups:
        values = [b for g, b, _ in rows if g == group and b is not None]
        print(f"{group:22} min {min(values):.3f}  max {max(values):.3f}")
    return 0


# ── step 3: ask ─────────────────────────────────────────────────────────────────────────────
def ask_once(http: httpx2.Client, target: Target, question: str) -> dict[str, Any]:
    started = time.monotonic()
    first: float | None = None
    answer: dict[str, Any] = {}
    total = 0.0
    request = {"question": question, "scope": target.scope}
    headers = {"Authorization": f"Bearer {target.token}"}
    with http.stream("POST", "/api/v1/questions", json=request, headers=headers) as response:
        if response.status_code != 200:
            response.read()
            code = response.json().get("detail", {}).get("code", response.status_code)
            return {"question": question, "refused": code}
        for line in response.iter_lines():
            if not line:
                continue
            event = cast(dict[str, Any], json.loads(line))
            if event["type"] == "delta" and first is None:
                first = time.monotonic() - started
            if event["type"] == "final":
                answer = event["answer"]
                total = time.monotonic() - started
    return {"question": question, "first_s": first, "total_s": total, "answer": answer}


def ask(args: argparse.Namespace) -> int:
    token = os.environ.get("LITLENS_TOKEN", "")
    scope = os.environ.get("LITLENS_SCOPE", "library")
    if not token:
        settings = load_settings({})
        assert_local_target(settings.url)
        state = load_state(args.state)
        token = sign_in_with_password(settings, state["email"], PASSWORD)
    target = Target(api_url(), token, scope)
    http = httpx2.Client(base_url=target.api, timeout=httpx2.Timeout(120, connect=10))
    plan = [*ANSWERABLE, *UNANSWERABLE_FAR[:1], *UNANSWERABLE_NEAR[:2]]
    # Interleave so a short run still shows both kinds.
    order = [q for pair in zip(plan[:4], plan[4:], strict=False) for q in pair] + plan[:0]
    questions = (order + [q for q in plan if q not in order])[: args.max]
    totals = {"in": 0, "out": 0}
    for number, question in enumerate(questions):
        if number and args.pace:
            time.sleep(args.pace)  # the AI's per-minute token limit is about 2 of these a minute
        got = ask_once(http, target, question)
        if "refused" in got:
            print(f"REFUSED {got['refused']}: {question}")
            continue
        answer = got["answer"]
        usage = cast(dict[str, int], answer.get("usage") or {})
        totals["in"] += usage.get("input_tokens", 0)
        totals["out"] += usage.get("output_tokens", 0)
        first = got["first_s"]
        print(
            f"{answer['status']:11} first {first if first is None else round(first, 2)} s, "
            f"total {got['total_s']:.2f} s, tokens {usage.get('input_tokens', 0)} in "
            f"{usage.get('output_tokens', 0)} out, cited {len(answer['sources'])} of "
            f"{answer['sources_sent']} sent, removed {answer['removed']} | {question}"
        )
        for sentence in answer["sentences"]:
            print(f"      {sentence['text']}  {len(sentence['citations'])} source(s)")
        if answer.get("not_covered"):
            print(f"      NOT COVERED (own field): {answer['not_covered']}")
        print(f"      timing {json.dumps(answer.get('timing'))}")
    print(f"tokens in total: {totals['in']} in, {totals['out']} out")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    steps = parser.add_subparsers(dest="step", required=True)
    one = steps.add_parser("prepare")
    one.add_argument("--pdfs", required=True)
    one.add_argument("--state", required=True)
    one.add_argument("--parser", choices=["auto", "docling", "pdfium"], default="auto")
    two = steps.add_parser("calibrate")
    two.add_argument("--state", required=True)
    three = steps.add_parser("ask")
    three.add_argument("--state", default="")
    three.add_argument("--max", type=int, default=7)
    three.add_argument("--pace", type=float, default=0, help="seconds to wait between questions")
    args = parser.parse_args()
    return {"prepare": prepare, "calibrate": calibrate, "ask": ask}[args.step](args)


if __name__ == "__main__":
    raise SystemExit(main())

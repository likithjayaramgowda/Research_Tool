"""Make three sample paper cards for a person to read (slice 3.1, D43), one per demo topic.

Run from the repository root, at night, with local Supabase running:

    set -a; . ./.env.local; set +a
    uv run python scripts/demo_cards_sheet.py            # real Groq; refuses outside 11 pm to 7 am
    uv run python scripts/demo_cards_sheet.py --dry-run  # the scripted model: no Groq, any time

What it does, in order:

1. Reads one ready paper of each demo topic, with its passages and their vectors, from the HOSTED
   database, read-only (nothing is written there).
2. Copies the three into a fresh local student's own library (the local database only).
3. Starts this repository's API on a spare port and asks it, as that student, to make each card:
   the same search, prompt, model, checks and saving as the real button.
4. Writes docs/demo/cards-sheet.md: every sentence beside the full text of the passages it cites,
   and the real token counts of each card.

Tokens are added to the machine-wide eval ledger (evals/runner.py) so the 100K-a-day cap for bulk
Groq use counts them, and the run stops before a card that could take it over. Nothing is published:
a person reads the sheet first.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, cast

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "evals")]

Row = dict[str, Any]

#: One paper from each demo topic (the ids are the demo collections', in the migrations).
TOPICS = {
    "RAG and LLM evaluation": "00000000-0000-0000-0000-0000000000de",
    "Exoplanet atmospheres": "00000000-0000-0000-0000-0000000000e1",
    "Remote work": "00000000-0000-0000-0000-0000000000e2",
}
FIELD_NAMES = ("question", "method", "data", "findings", "limitations")
PORT = 8200
#: Groq's gpt-oss-120b allows 8,000 tokens a minute; a card is about 6,000, so wait out the minute.
PAUSE_SECONDS = 75
#: What a card may take, for the cap check (inputs about 6K, output at most 1K).
TOKENS_A_CARD = 8_000
TURNSTILE_TEST_TOKEN = "XXXX.DUMMY.TOKEN.XXXX"
SHEET = ROOT / "docs" / "demo" / "cards-sheet.md"
API_LOG = ROOT / "evals" / ".cache" / "cards-api.log"


def is_night(hour: int) -> bool:
    """11 pm to 7 am on this machine's clock, when the live site is quiet (same rule as evals)."""
    return hour >= 23 or hour < 7


def room_for_a_card(used: int, cap: int) -> bool:
    """May another card start without taking the last 24 hours over the cap?"""
    return used + TOKENS_A_CARD <= cap


def _obj(value: object) -> dict[str, Any]:
    """A JSON object, or an empty one if the value is missing or something else."""
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    """A JSON list of objects, or an empty list."""
    return [_obj(x) for x in cast("list[object]", value)] if isinstance(value, list) else []


def passage_label(source: Mapping[str, Any]) -> str:
    """Where a passage is: its section and pages, for the sheet."""
    start, end = source.get("page_start"), source.get("page_end")
    pages = "" if start is None else f"p. {start}" if start == end else f"pp. {start}-{end}"
    return " ".join(x for x in (str(source.get("section") or ""), pages) if x) or "passage"


def render_card(topic: str, paper: Mapping[str, Any], reply: Mapping[str, Any]) -> str:
    """One card for the review sheet: each sentence, then the full passages it cites."""
    usage = _obj(reply.get("usage"))
    spent = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    lines = [f"## {topic}: {paper.get('title') or paper.get('original_filename')}", ""]
    lines.append(
        f"- Status: **{reply.get('status')}**; model {reply.get('model')}; prompt "
        f"{reply.get('prompt_version')}; {reply.get('sources_sent')} passages sent; "
        f"{reply.get('removed')} sentences removed by the checks."
    )
    lines.append(
        f"- Tokens: {usage.get('input_tokens', 0)} in, {usage.get('output_tokens', 0)} out "
        f"({spent} in all)."
    )
    lines.append("")
    sources = {str(s["chunk_id"]): s for s in _rows(reply.get("sources"))}
    fields = _obj(reply.get("fields"))
    for name in FIELD_NAMES:
        sentences = _rows(fields.get(name))
        lines.append(f"### {name.capitalize()}")
        if not sentences:
            lines += ["", "_Not found in the passages LitLens read._", ""]
            continue
        for sentence in sentences:
            lines += ["", f"- {sentence['text']}"]
            for chunk in cast("list[str]", sentence.get("citations") or []):
                source = sources.get(str(chunk))
                if source is None:
                    lines.append(f"  - cites a passage not in the reply ({chunk})")
                    continue
                lines.append(f"  - cites **{passage_label(source)}**:")
                lines += [f"    > {line}" for line in str(source["text"]).strip().splitlines()]
        lines.append("")
    return "\n".join(lines)


def render_sheet(cards: Sequence[str], total_tokens: int, when: str) -> str:
    """The whole review sheet: a short preface, then each card."""
    head = [
        "# Sample paper cards, to read before anything is published",
        "",
        f"Made {when} with the real API, model and checks (`scripts/demo_cards_sheet.py`): one "
        "paper from each demo topic, copied into a throwaway local student's library.",
        f"Tokens spent in all: {total_tokens}.",
        "",
        "For each sentence, read the passage it cites. A card can still be wrong in ways the "
        "checks cannot see: they prove a sentence cites a passage that was sent and that its "
        "quoted words and numbers are in it, not that the passage supports the claim.",
        "",
    ]
    return "\n".join(head) + "\n" + "\n\n".join(cards) + "\n"


# ── the I/O parts (not unit-tested: they need Supabase, Docker and, at night, Groq) ───────────
def local_status() -> dict[str, str]:
    """The local Supabase's URL and keys."""
    done = subprocess.run(
        ["supabase", "status", "-o", "env"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    return dict(
        line.replace('"', "").split("=", 1)
        for line in done.stdout.splitlines()
        if "=" in line and line[0].isupper()
    )


def request(
    url: str,
    *,
    body: object = None,
    headers: Mapping[str, str] | None = None,
    timeout: int = 180,
) -> Any:  # noqa: ANN401 (the server's JSON, of any shape)
    """One JSON request; a refusal ends the run with what the server said."""
    data = None if body is None else json.dumps(body).encode()
    sent = {"content-type": "application/json", **(headers or {})}
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, data=data, headers=sent), timeout=timeout
        ) as reply:
            return json.loads(reply.read() or "null")
    except urllib.error.HTTPError as error:
        raise SystemExit(f"{url} answered {error.code}: {error.read()[:300]!r}") from error


def export_papers() -> list[tuple[str, Row, list[Row]]]:
    """The first ready paper (by title) of each topic, with its passages, from hosted, read-only."""
    import corpus

    found: list[tuple[str, Row, list[Row]]] = []
    for topic, collection in TOPICS.items():
        papers = corpus.hosted(
            "select to_jsonb(p) as row from public.papers p "
            f"where p.collection_id = '{collection}' and p.status = 'ready' "
            "order by p.title limit 1"
        )
        paper = cast(Row, papers[0]["row"])
        chunks = corpus.hosted(
            "select to_jsonb(k) - 'fts' as row from public.chunks k "
            f"where k.paper_id = '{paper['id']}' order by k.ordinal"
        )
        found.append((topic, paper, [cast(Row, c["row"]) for c in chunks]))
    return found


def new_student(status: Mapping[str, str]) -> tuple[str, str]:
    """A fresh local student. Returns their access token and their library's collection id."""
    api, anon = status["API_URL"], status["ANON_KEY"]
    session = request(
        f"{api}/auth/v1/signup",
        body={
            "email": f"cards-sheet-{int(time.time())}@litlens.test",
            "password": "local-test-password",
            "gotrue_meta_security": {"captcha_token": TURNSTILE_TEST_TOKEN},
        },
        headers={"apikey": anon},
    )
    token = session["access_token"]
    made = request(
        f"{api}/rest/v1/collections?select=id",
        body={"owner_id": session["user"]["id"], "name": "Sample cards"},
        headers={
            "apikey": anon,
            "authorization": f"Bearer {token}",
            "prefer": "return=representation",
        },
    )
    return token, str(made[0]["id"])


def copy_into_library(collection: str, found: Sequence[tuple[str, Row, list[Row]]]) -> None:
    """Put the exported papers and passages into the student's library, in the local database."""
    import corpus

    for _topic, paper, chunks in found:
        mine = {**paper, "collection_id": collection}
        corpus.psql(
            # A copy left by an earlier run goes first (its cards and passages go with it).
            f"begin; delete from public.papers where id = '{paper['id']}'; "
            + corpus.insert_sql("papers", [mine])
            + (corpus.insert_sql("chunks", chunks) if chunks else "")
            + " commit;"
        )


def start_api(status: Mapping[str, str], dry_run: bool) -> subprocess.Popen[bytes]:
    """This repository's API on a spare port, against the local database."""
    env = {
        **os.environ,
        "NEXT_PUBLIC_SUPABASE_URL": status["API_URL"],
        "NEXT_PUBLIC_SUPABASE_ANON_KEY": status["ANON_KEY"],
    }
    if dry_run:
        env["LITLENS_FAKE_LLM"] = "1"
    else:
        env.pop("LITLENS_FAKE_LLM", None)
    API_LOG.parent.mkdir(parents=True, exist_ok=True)
    api = subprocess.Popen(
        ["uv", "run", "uvicorn", "app.main:app", "--app-dir", "api", "--port", str(PORT)],
        cwd=ROOT,
        env=env,
        stdout=API_LOG.open("wb"),
        stderr=subprocess.STDOUT,
    )
    for _ in range(60):
        try:
            if request(f"http://127.0.0.1:{PORT}/api/v1/health", timeout=3):
                return api
        except (SystemExit, OSError):
            time.sleep(1)
    api.terminate()
    raise SystemExit("the API did not start")


def main(argv: Sequence[str] | None = None) -> int:
    """Check the gate, make the three cards, write the sheet."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="the scripted model: no Groq")
    parser.add_argument("--out", type=Path, default=SHEET)
    args = parser.parse_args(argv)
    if not args.dry_run:
        if not is_night(datetime.now().hour):
            print("cards use Groq, so they run at night (11 pm to 7 am). Use --dry-run to test.")
            return 2
        if not os.environ.get("GROQ_API_KEY"):
            print("GROQ_API_KEY is not set (set -a; . ./.env.local; set +a)")
            return 2
    import runner

    ledger = runner.Ledger(runner.default_ledger_path())
    status = local_status()
    found = export_papers()
    token, collection = new_student(status)
    copy_into_library(collection, found)
    api = start_api(status, args.dry_run)
    cards: list[str] = []
    spent = 0
    try:
        for i, (topic, paper, _chunks) in enumerate(found):
            used = max(ledger.used().values(), default=0)
            if not args.dry_run and not room_for_a_card(used, runner.MAX_TOKENS_A_RUN):
                print(f"stopped: {used} tokens used in 24 hours; the cap leaves no room for a card")
                break
            if i and not args.dry_run:
                time.sleep(PAUSE_SECONDS)
            reply = request(
                f"http://127.0.0.1:{PORT}/api/v1/papers/{paper['id']}/card",
                body={},
                headers={"authorization": f"Bearer {token}"},
            )
            usage = _obj(reply.get("usage"))
            tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
            spent += tokens
            if not args.dry_run and reply.get("model"):
                ledger.add(str(reply["model"]), tokens)
            cards.append(render_card(topic, paper, reply))
            print(f"{topic}: {reply['status']}, {tokens} tokens")
    finally:
        api.terminate()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_sheet(cards, spent, datetime.now().strftime("%Y-%m-%d %H:%M")))
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

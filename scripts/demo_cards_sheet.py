"""Make paper cards for a person to read before anything is published (slice 3.1, D43).

Run from the repository root, at night, with local Supabase running:

    set -a; . ./.env.local; set +a
    uv run python scripts/demo_cards_sheet.py            # real Groq; refuses outside 11 pm to 7 am
    uv run python scripts/demo_cards_sheet.py --dry-run  # the scripted model: no Groq, any time
    uv run python scripts/demo_cards_sheet.py --render-only --verdicts v.json   # no model at all

What it does, in order:

1. Reads the papers to carry (all 10 of the RAG demo topic, and the first ready paper of each of the
   other two topics) with their passages and vectors from the HOSTED database, read-only.
2. Copies them into a fresh local student's own library (the local database only).
3. Starts this repository's API on a spare port and asks it, as that student, to make each card:
   the same search, prompt, model, checks and saving as the real button.
4. Writes docs/demo/cards-sheet.md: for each sentence a tick box, the sentence, the full text of the
   passages it cites (with paper and page), the exact quote of a limitation, and a verdict; empty
   fields are marked. Raw replies are kept in evals/.cache so the sheet can be drawn again.

Tokens are added to the machine-wide eval ledger (evals/runner.py) so the 100K-a-day cap for bulk
Groq use counts them, and the run stops before a card that could take it over. Nothing is published:
a person reads the sheet first.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from litlens_core.references import looks_like_references

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "evals")]

Row = dict[str, Any]

#: The demo topics (the ids are the demo collections', in the migrations) and how many papers of
#: each to carry: all of the RAG topic's, and the first ready one (by title) of the others.
TOPICS: dict[str, tuple[str, int | None]] = {
    "RAG and LLM evaluation": ("00000000-0000-0000-0000-0000000000de", None),
    "Exoplanet atmospheres": ("00000000-0000-0000-0000-0000000000e1", 1),
    "Remote work": ("00000000-0000-0000-0000-0000000000e2", 1),
}
FIELD_NAMES = ("question", "method", "data", "findings", "limitations")
#: The raw replies of the last run, so the sheet can be drawn again without the model.
REPLIES = ROOT / "evals" / ".cache" / "cards-replies.json"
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


def passage_label(source: Mapping[str, Any], title: str = "") -> str:
    """Where a passage is: its paper, section and pages, for the sheet."""
    start, end = source.get("page_start"), source.get("page_end")
    pages = "" if start is None else f"p. {start}" if start == end else f"pp. {start}-{end}"
    section = str(source.get("section") or "")
    parts = [x for x in (f"{title}," if title else "", section, pages) if x]
    return " ".join(parts) or "passage"


def quotes_in(text: str) -> list[str]:
    """The words inside double quotation marks (the exact quote a limitation carries)."""
    return [a or b for a, b in re.findall(r'"([^"]+)"|\u201c([^\u201d]+)\u201d', text)]


def empty_fields(reply: Mapping[str, Any]) -> list[str]:
    """The fields that came back empty."""
    fields = _obj(reply.get("fields"))
    return [name for name in FIELD_NAMES if not _rows(fields.get(name))]


def render_card(
    topic: str,
    paper: Mapping[str, Any],
    reply: Mapping[str, Any],
    verdicts: Mapping[str, str] | None = None,
    notes: Mapping[str, Sequence[str]] | None = None,
) -> str:
    """One card for the review sheet: each sentence with a tick box, then the passages it cites.

    `verdicts` maps "findings.2" (field, then the sentence's place in it) to a reader's verdict;
    `notes` maps the same key to extra lines shown under the sentence (what a check would remove).
    A field the model wrote something for and a check took out is marked as left out, not empty.
    """
    verdicts = verdicts or {}
    notes = notes or {}
    left_out = {str(x) for x in cast("list[object]", reply.get("left_out") or [])}
    title = str(paper.get("title") or paper.get("original_filename"))
    usage = _obj(reply.get("usage"))
    spent = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    lines = [f"## {topic}: {title}", ""]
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
    if reply.get("status") == "failed":
        lines += [f"**FAILED, no card was made:** {reply.get('message')}", ""]
        return "\n".join(lines)
    sources = {str(s["chunk_id"]): s for s in _rows(reply.get("sources"))}
    fields = _obj(reply.get("fields"))
    for name in FIELD_NAMES:
        sentences = _rows(fields.get(name))
        lines.append(f"### {name.capitalize()}")
        if not sentences:
            if name in left_out:
                lines += [
                    "",
                    "**LEFT OUT:** _Left out: LitLens could not confirm it in the passages._",
                    "",
                ]
            else:
                lines += ["", "**EMPTY:** _Not found in the passages LitLens read._", ""]
            continue
        for number, sentence in enumerate(sentences, start=1):
            key = f"{name}.{number}"
            lines += ["", f"- [ ] **{name.capitalize()} {number}.** {sentence['text']}"]
            if name == "limitations":
                lines += [f'  - Quote to judge: "{q}"' for q in quotes_in(str(sentence["text"]))]
            for chunk in cast("list[str]", sentence.get("citations") or []):
                source = sources.get(str(chunk))
                if source is None:
                    lines.append(f"  - cites a passage not in the reply ({chunk})")
                    continue
                lines.append(f"  - cites **{passage_label(source, title)}**:")
                lines += [f"    > {line}" for line in str(source["text"]).strip().splitlines()]
            lines += [f"  - {note}" for note in notes.get(key, ())]
            lines.append(f"  - Verdict: {verdicts.get(key, '_not yet read_')}")
        lines.append("")
    return "\n".join(lines)


def render_overview(replies: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]]) -> str:
    """A table at the top of the sheet: one row per paper."""
    rows = [
        "| Paper | Status | Passages | Removed | Empty fields | Tokens |",
        "|---|---|---|---|---|---|",
    ]
    for _topic, paper, reply in replies:
        usage = _obj(reply.get("usage"))
        spent = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
        left = {str(x) for x in cast("list[object]", reply.get("left_out") or [])}
        empty = ", ".join(f"{f} (left out)" if f in left else f for f in empty_fields(reply))
        empty = empty or "none"
        title = str(paper.get("title") or "").replace("|", "/")[:60]
        rows.append(
            f"| {title} | {reply.get('status')} | {reply.get('sources_sent')} | "
            f"{reply.get('removed')} | {empty} | {spent} |"
        )
    return "\n".join(rows)


def render_sheet(
    cards: Sequence[str],
    total_tokens: int,
    when: str,
    overview: str = "",
    version: str = "card@2",
) -> str:
    """The whole review sheet: a short preface, the overview, then each card."""
    head = [
        f"# Paper cards ({version}), to read before anything is published",
        "",
        f"Made {when} with the real API, model and checks (`scripts/demo_cards_sheet.py`): the "
        "10 RAG papers and the first paper of each of the other two topics, copied into a "
        "throwaway local student's library.",
        f"Tokens spent in all: {total_tokens}.",
        "",
        "For each sentence, tick the box if you would publish it, and read the passage it cites. "
        "A card can still be wrong in ways the checks cannot see: they prove a sentence cites a "
        "passage that was sent and that its quoted words and numbers are in it, not that the "
        "passage supports the claim. A limitation also carries an exact quote, so you can judge "
        "at a glance whether the passage presents it as a weakness, a restriction or future "
        "work. Empty fields are marked **EMPTY**. Each verdict is the reviewer's own reading of "
        "the sentence against its passages: **supported**, **partly** or **unsupported**.",
        "",
    ]
    if overview:
        head += [overview, ""]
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
        raise RefusedError(error.code, error.read()[:300].decode("utf-8", "replace")) from error


class RefusedError(Exception):
    """The server answered with an error status."""

    def __init__(self, status: int, body: str) -> None:
        super().__init__(f"answered {status}: {body}")
        self.status = status
        self.body = body

    @property
    def busy(self) -> bool:
        """Groq was out of room for a moment (the API says provider_busy): worth waiting for."""
        return self.status == 429 and "provider_busy" in self.body


def export_papers() -> list[tuple[str, Row, list[Row]]]:
    """The papers to carry, with their passages, from hosted, read-only."""
    import corpus

    found: list[tuple[str, Row, list[Row]]] = []
    for topic, (collection, limit) in TOPICS.items():
        papers = corpus.hosted(
            "select to_jsonb(p) as row from public.papers p "
            f"where p.collection_id = '{collection}' and p.status = 'ready' "
            f"order by p.title{'' if limit is None else f' limit {limit}'}"
        )
        for found_paper in papers:
            paper = cast(Row, found_paper["row"])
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


#: A signed-in student may make 10 cards a day (the real allowance) and every try, even a refused
#: one that was already charged, spends one; so each student here gets only this many papers and
#: keeps spare tries for the ones Groq makes busy.
CARDS_A_STUDENT = 6


def students_for(
    status: Mapping[str, str], found: Sequence[tuple[str, Row, list[Row]]]
) -> dict[str, str]:
    """Fresh local students, each holding up to CARDS_A_STUDENT of the papers. Returns the access
    token to use for each paper id."""
    tokens: dict[str, str] = {}
    for start in range(0, len(found), CARDS_A_STUDENT):
        batch = found[start : start + CARDS_A_STUDENT]
        token, collection = new_student(status)
        copy_into_library(collection, batch)
        tokens.update({str(paper["id"]): token for _topic, paper, _chunks in batch})
    return tokens


def with_bibliographies_marked(chunks: Sequence[Row]) -> list[Row]:
    """The passages with `is_reference` set on those that are mostly bibliography entries, as the
    worker now does for new papers. Only this local copy is changed, never hosted."""
    return [
        {**c, "is_reference": True} if looks_like_references(str(c["text"])) else dict(c)
        for c in chunks
    ]


def copy_into_library(collection: str, found: Sequence[tuple[str, Row, list[Row]]]) -> None:
    """Put the exported papers and passages into the student's library, in the local database."""
    import corpus

    for _topic, paper, chunks in found:
        mine = {**paper, "collection_id": collection}
        corpus.psql(
            # A copy left by an earlier run goes first (its cards and passages go with it).
            f"begin; delete from public.papers where id = '{paper['id']}'; "
            + corpus.insert_sql("papers", [mine])
            + (corpus.insert_sql("chunks", with_bibliographies_marked(chunks)) if chunks else "")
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
        except (RefusedError, OSError):
            time.sleep(1)
    api.terminate()
    raise SystemExit("the API did not start")


#: How many times a card is tried again when Groq is busy, and how long to wait before each.
BUSY_RETRIES = 3
BUSY_WAIT_SECONDS = 90


def failed(message: str) -> Row:
    """A reply that stands for a card that could not be made, so the run carries on."""
    return {
        "status": "failed",
        "message": message,
        "model": None,
        "prompt_version": None,
        "sources_sent": 0,
        "removed": 0,
        "usage": None,
        "fields": {},
        "sources": [],
    }


def ask_for_card(
    url: str, token: str, sleep: Callable[[float], None] = time.sleep, retries: int = BUSY_RETRIES
) -> Row:
    """Ask for one card. A busy model is waited out and asked again; anything else that goes wrong
    becomes a `failed` reply, so one bad card never ends the night."""
    for attempt in range(retries + 1):
        try:
            return cast(Row, request(url, body={}, headers={"authorization": f"Bearer {token}"}))
        except RefusedError as error:
            if error.busy and attempt < retries:
                sleep(BUSY_WAIT_SECONDS)
                continue
            return failed(str(error))
        except OSError as error:  # a timeout or a dropped connection
            return failed(f"no answer: {error}")
    return failed("gave up")  # unreachable; keeps the return type honest


def total_tokens(replies: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]]) -> int:
    """Tokens spent in all, from each reply's usage."""
    total = 0
    for _topic, _paper, reply in replies:
        usage = _obj(reply.get("usage"))
        total += int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
    return total


def draw(
    replies: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
    verdicts: Mapping[str, Mapping[str, str]],
    when: str,
) -> str:
    """The sheet from the saved replies. `verdicts` maps a paper id to {"findings.2": text}."""
    cards = [
        render_card(topic, paper, reply, verdicts.get(str(paper.get("id")), {}))
        for topic, paper, reply in replies
    ]
    versions = {str(r.get("prompt_version")) for _t, _p, r in replies if r.get("prompt_version")}
    version = versions.pop() if len(versions) == 1 else "card@2"
    return render_sheet(cards, total_tokens(replies), when, render_overview(replies), version)


def load_replies(path: Path) -> list[tuple[str, Row, Row]]:
    """The replies saved by an earlier run: [(topic, paper, reply)]."""
    saved = json.loads(path.read_text())
    return [(str(t), cast(Row, p), cast(Row, r)) for t, p, r in saved]


def main(argv: Sequence[str] | None = None) -> int:
    """Check the gate, make the cards, write the sheet."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="the scripted model: no Groq")
    parser.add_argument("--render-only", action="store_true", help="draw the sheet again")
    parser.add_argument("--verdicts", type=Path, help="JSON: paper id -> {'findings.2': verdict}")
    parser.add_argument("--resume", action="store_true", help="skip papers already done")
    parser.add_argument(
        "--only", help="comma-separated starts of the titles to make; the others are skipped"
    )
    parser.add_argument("--replies", type=Path, default=REPLIES)
    parser.add_argument("--out", type=Path, default=SHEET)
    args = parser.parse_args(argv)
    verdicts = (
        cast("dict[str, dict[str, str]]", json.loads(args.verdicts.read_text()))
        if (args.verdicts)
        else {}
    )
    when = datetime.now().strftime("%Y-%m-%d %H:%M")
    if args.render_only:
        args.out.write_text(draw(load_replies(args.replies), verdicts, when))
        print(f"wrote {args.out}")
        return 0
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
    found = [
        f
        for f in export_papers()
        if not args.only or any(str(f[1]["title"]).startswith(o) for o in args.only.split(","))
    ]
    tokens_of = students_for(status, found)
    api = start_api(status, args.dry_run)
    made: list[tuple[str, Row, Row]] = (
        [m for m in load_replies(args.replies) if m[2].get("status") != "failed"]
        if args.resume and args.replies.exists()
        else []
    )
    done = {str(paper["id"]) for _t, paper, _r in made}
    try:
        for i, (topic, paper, _chunks) in enumerate(found):
            if str(paper["id"]) in done:
                continue
            used = max(ledger.used().values(), default=0)
            if not args.dry_run and not room_for_a_card(used, runner.MAX_TOKENS_A_RUN):
                print(f"stopped: {used} tokens used in 24 hours; the cap leaves no room for a card")
                break
            if i and not args.dry_run:
                time.sleep(PAUSE_SECONDS)
            reply = ask_for_card(
                f"http://127.0.0.1:{PORT}/api/v1/papers/{paper['id']}/card",
                tokens_of[str(paper["id"])],
            )
            usage = _obj(reply.get("usage"))
            tokens = int(usage.get("input_tokens", 0)) + int(usage.get("output_tokens", 0))
            if not args.dry_run and reply.get("model"):
                ledger.add(str(reply["model"]), tokens)
            made.append((topic, paper, reply))
            args.replies.parent.mkdir(parents=True, exist_ok=True)
            args.replies.write_text(json.dumps(made))  # kept after every card
            print(f"{paper['title'][:50]}: {reply['status']}, {tokens} tokens", flush=True)
    finally:
        api.terminate()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(draw(made, verdicts, when))
    print(f"wrote {args.out}")
    return (
        0
        if all(r.get("status") != "failed" for _t, _p, r in made) and len(made) == len(found)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())

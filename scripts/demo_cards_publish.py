"""The 10 demo cards to publish (slice 3.1, round 4): the reading sheet, and the one transaction.

    uv run python scripts/demo_cards_publish.py sheet          # docs/demo/cards-publish-sheet.md
    uv run python scripts/demo_cards_publish.py check          # read-only: hosted has the papers,
                                                               # the passages and the new columns
    uv run python scripts/demo_cards_publish.py apply --approved   # ONE statement, writes hosted
    uv run python scripts/demo_cards_publish.py verify         # the 10 cards are there, as saved
    uv run python scripts/demo_cards_publish.py undo --approved    # deletes exactly those 10 cards

The set is fixed by the owner's reading (2026-12-31) and is exactly 51 sentences, or nothing is
written: four papers keep their card@2 cards minus the sentences the owner removed; four use card@3
minus the ones the owner removed; RAGBench and Seven Failure Points use card@2 because it kept
more useful fields. Each card is stored with the prompt version that wrote it, `checked =
'person'` (the page says "Written by AI, checked by a person") and no warnings.

`apply` and `undo` are a single SQL statement that raises, and so changes nothing, unless exactly
10 rows change. Hosted work goes in the order of D32: the migration first (`check` fails until it
is there), then this.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

sys.path[:0] = [str(Path(__file__).resolve().parent)]

import card_support_eval as ev  # noqa: E402
import cards_final_sheet as final  # noqa: E402
import demo_cards_sheet as sheet  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "demo" / "cards-publish-sheet.md"
#: The card@3 drafts from the night run of 2026-12-30, kept in the repo so the set can be rebuilt.
ROUND3 = ROOT / "docs" / "demo" / "cards-round3-replies.json"
Row = dict[str, Any]
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

#: The owner's total. Anything else means the set was changed by accident: stop.
EXPECTED_SENTENCES = 51
EXPECTED_CARDS = 10

#: Cards written with card@2, minus the sentences the owner removed in the first reading
#: (`card_support_eval.REMOVE`). RAGBench and Seven Failure Points are here on purpose.
CARD2 = (
    "Making Retrieval",
    "Ragas",
    "SelfCheckGPT",
    "Who Validates",
    "RAGBench",
    "Seven Failure Points",
)
#: Cards written with card@3, minus these sentence ids (the owner's second reading).
CARD3: dict[str, frozenset[str]] = {
    "ARES": frozenset({"findings1"}),
    "Dense X": frozenset({"data2", "findings1"}),
    "RAGChecker": frozenset(),
    "Self-RAG": frozenset({"findings2"}),
}
#: The order of the sheet and of the paper list.
ORDER = (
    "Making Retrieval",
    "Ragas",
    "SelfCheckGPT",
    "Who Validates",
    "ARES",
    "Dense X",
    "RAGBench",
    "RAGChecker",
    "Self-RAG",
    "Seven Failure Points",
)
FIELDS = ev.FIELD_NAMES


@dataclass(frozen=True)
class Chosen:
    """One card as it will be published."""

    topic: str
    paper: Mapping[str, Any]
    reply: Mapping[str, Any]

    @property
    def paper_id(self) -> str:
        return str(self.paper["id"])

    @property
    def prompt_version(self) -> str:
        return str(self.reply["prompt_version"])

    def sentences(self) -> int:
        fields = cast("dict[str, list[Any]]", self.reply["fields"])
        return sum(len(fields.get(name) or []) for name in FIELDS)


def _start(title: str, names: Sequence[str]) -> str | None:
    return next((n for n in names if title.startswith(n)), None)


def demo_set(
    round2: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
    drafts: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
) -> list[Chosen]:
    """The 10 cards, in sheet order. Raises unless there are 10 and 51 sentences in all."""
    found: dict[str, Chosen] = {}
    for topic, paper, reply in round2:
        name = _start(str(paper["title"]), CARD2)
        if name is None:
            continue
        mine, _origin = final.without(reply, ev.owner_removes(str(paper["title"])))
        found[name] = Chosen(topic, paper, mine)
    for topic, paper, reply in drafts:
        name = _start(str(paper["title"]), tuple(CARD3))
        if name is None:
            continue
        mine, _origin = final.without(reply, set(CARD3[name]))
        found[name] = Chosen(topic, paper, mine)
    chosen = [found[n] for n in ORDER if n in found]
    total = sum(c.sentences() for c in chosen)
    if len(chosen) != EXPECTED_CARDS or total != EXPECTED_SENTENCES:
        raise ValueError(
            f"STOP: expected {EXPECTED_CARDS} cards and {EXPECTED_SENTENCES} sentences, "
            f"got {len(chosen)} and {total}"
        )
    for card in chosen:
        if card.reply.get("prompt_version") not in ("card@2", "card@3"):
            raise ValueError(f"STOP: {card.paper['title']} has no known prompt version")
    return chosen


def render_card(card: Chosen) -> str:
    """The sheet's card: sentences with tick boxes and full passages. No verdict, no flag."""
    reply = card.reply
    title = str(card.paper["title"])
    left_out = {str(x) for x in cast("list[object]", reply.get("left_out") or [])}
    sources = {str(s["chunk_id"]): s for s in final._rows(reply.get("sources"))}  # pyright: ignore[reportPrivateUsage]
    fields = final._obj(reply.get("fields"))  # pyright: ignore[reportPrivateUsage]
    lines = [f"## {title}", "", f"- Prompt: {reply.get('prompt_version')}", ""]
    for name in FIELDS:
        sentences = final._rows(fields.get(name))  # pyright: ignore[reportPrivateUsage]
        lines.append(f"### {name.capitalize()}")
        if not sentences:
            text = (
                "_Left out: LitLens could not confirm it in the passages._"
                if name in left_out
                else "_Not found in the passages LitLens read._"
            )
            lines += ["", text, ""]
            continue
        for number, sentence in enumerate(sentences, start=1):
            lines += ["", f"- [ ] **{name.capitalize()} {number}.** {sentence['text']}"]
            if name == "limitations":
                lines += [
                    f'  - Quote to judge: "{q}"' for q in sheet.quotes_in(str(sentence["text"]))
                ]
            for chunk in cast("list[str]", sentence.get("citations") or []):
                source = sources.get(str(chunk))
                if source is None:
                    raise ValueError(f"STOP: {title} cites a passage that was not saved ({chunk})")
                lines.append(f"  - cites **{sheet.passage_label(source, title)}**:")
                lines += [f"    > {line}" for line in str(source["text"]).strip().splitlines()]
        lines.append("")
    return "\n".join(lines)


def render_sheet(chosen: Sequence[Chosen], when: str) -> str:
    total = sum(c.sentences() for c in chosen)
    head = [
        "# Demo cards to publish: read fresh",
        "",
        f"Made {when}. {len(chosen)} cards, {total} sentences: exactly what would be published, "
        "and nothing else. Each sentence has a tick box and the passages it cites, in full. "
        "There are no verdicts and no model flags here.",
        "",
        "Write **cards read and approved** when you are happy; until then nothing goes to hosted.",
        "",
    ]
    return "\n".join(head) + "\n" + "\n\n".join(render_card(c) for c in chosen) + "\n"


# ── the rows ────────────────────────────────────────────────────────────────────────────────
def row_of(card: Chosen, created_at: str) -> Row:
    """The `paper_cards` row for one card: the columns, the citations, who checked it."""
    fields = final._obj(card.reply.get("fields"))  # pyright: ignore[reportPrivateUsage]
    columns: Row = {}
    citations: Row = {}
    for name in FIELDS:
        sentences = final._rows(fields.get(name))  # pyright: ignore[reportPrivateUsage]
        columns[name] = " ".join(str(s["text"]) for s in sentences) or None
        if sentences:
            citations[name] = [
                {"text": str(s["text"]), "chunks": [str(c) for c in s["citations"]]}
                for s in sentences
            ]
    return {
        "paper_id": card.paper_id,
        **columns,
        "citations": citations,
        "left_out": [str(x) for x in cast("list[object]", card.reply.get("left_out") or [])],
        "model": str(card.reply["model"]),
        "prompt_version": card.prompt_version,
        "checked": "person",
        "created_at": created_at,
    }


def chunk_ids(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """Every passage the rows cite, once each, in a stable order."""
    seen: dict[str, None] = {}
    for row in rows:
        for parts in cast("dict[str, list[dict[str, Any]]]", row["citations"]).values():
            for part in parts:
                for chunk in cast("list[str]", part["chunks"]):
                    seen[chunk] = None
    return list(seen)


def check_rows(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """What is wrong with the rows (empty when they are fit to write)."""
    problems: list[str] = []
    if len(rows) != EXPECTED_CARDS:
        problems.append(f"{len(rows)} cards, not {EXPECTED_CARDS}")
    ids = [str(r["paper_id"]) for r in rows]
    if len(set(ids)) != len(ids) or not all(_UUID.match(i) for i in ids):
        problems.append("paper ids must be distinct uuids")
    if not all(_UUID.match(c) for c in chunk_ids(rows)):
        problems.append("a cited passage id is not a uuid")
    for row in rows:
        if row["checked"] != "person" or row["prompt_version"] not in ("card@2", "card@3"):
            problems.append(f"{row['paper_id']}: not a person-checked card@2/card@3")
        if not any(row[name] for name in FIELDS):
            problems.append(f"{row['paper_id']}: no text at all")
    return problems


def publish_sql(rows: Sequence[Mapping[str, Any]]) -> str:
    """One statement: write exactly these cards (replacing a paper's earlier one), or fail."""
    problems = check_rows(rows)
    if problems:
        raise ValueError("; ".join(problems))
    payload = json.dumps(list(rows), ensure_ascii=False)
    tag = "cards_payload"
    if f"${tag}$" in payload:
        raise ValueError("the payload contains the quoting tag")
    return (
        "do $$ declare n int; begin "
        "insert into public.paper_cards "
        "(paper_id, question, method, data, findings, limitations, citations, left_out, "
        "model, prompt_version, checked, created_at) "
        "select r.paper_id, r.question, r.method, r.data, r.findings, r.limitations, "
        "r.citations, coalesce(r.left_out, '{}'), r.model, r.prompt_version, r.checked, "
        "r.created_at "
        f"from jsonb_to_recordset(${tag}${payload}${tag}$::jsonb) as r("
        "paper_id uuid, question text, method text, data text, findings text, limitations text, "
        "citations jsonb, left_out text[], model text, prompt_version text, checked text, "
        "created_at timestamptz) "
        "on conflict (paper_id) do update set "
        "question = excluded.question, method = excluded.method, data = excluded.data, "
        "findings = excluded.findings, limitations = excluded.limitations, "
        "citations = excluded.citations, left_out = excluded.left_out, model = excluded.model, "
        "prompt_version = excluded.prompt_version, checked = excluded.checked, "
        "created_at = excluded.created_at; "
        "get diagnostics n = row_count; "
        f"if n <> {len(rows)} then "
        f"raise exception 'expected {len(rows)} cards written, wrote %', n; end if; "
        "end $$;"
    )


def undo_sql(paper_ids: Sequence[str]) -> str:
    """One statement: delete exactly these person-checked cards, or fail and change nothing."""
    if (
        len(paper_ids) != EXPECTED_CARDS
        or len(set(paper_ids)) != len(paper_ids)
        or not all(_UUID.match(i) for i in paper_ids)
    ):
        raise ValueError("ids must be exactly the 10 distinct paper ids")
    listed = ",".join(f"'{i}'" for i in paper_ids)
    return (
        "do $$ declare n int; begin "
        f"delete from public.paper_cards where paper_id in ({listed}) and checked = 'person'; "
        "get diagnostics n = row_count; "
        f"if n <> {len(paper_ids)} then "
        f"raise exception 'expected {len(paper_ids)} cards deleted, deleted %', n; end if; "
        "end $$;"
    )


# ── hosted (read-only unless `apply` or `undo`) ─────────────────────────────────────────────
def hosted_query(sql: str, *, write: bool) -> list[Row]:
    """Run SQL on the linked hosted project, as `reference_flag_hosted.py` does."""
    command = ["supabase", "db", "query", "--remote", sql, "--output-format", "json"]
    command.append("--yes" if write else "--read-only")
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or done.stdout.strip())
    parsed: Any = json.loads(done.stdout or "{}")
    if isinstance(parsed, dict):
        parsed = cast("dict[str, Any]", parsed).get("rows", [])
    return cast("list[Row]", parsed) if isinstance(parsed, list) else []


def check_hosted(rows: Sequence[Mapping[str, Any]], ask: Callable[[str], list[Row]]) -> list[str]:
    """What stops a write: the migration is not on hosted, or a paper or passage is missing."""
    problems: list[str] = []
    have = {
        str(r["column_name"])
        for r in ask(
            "select column_name from information_schema.columns "
            "where table_schema = 'public' and table_name = 'paper_cards' "
            "and column_name in ('left_out', 'checked')"
        )
    }
    for needed in ("left_out", "checked"):
        if needed not in have:
            problems.append(f"hosted has no paper_cards.{needed}: apply the migration first (D32)")
    ids = ",".join(f"'{r['paper_id']}'" for r in rows)
    papers = ask(f"select count(*) as n from public.papers where id in ({ids})")
    if int(papers[0]["n"]) != len(rows):
        problems.append("hosted is missing some of the 10 papers")
    cited = chunk_ids(rows)
    listed = ",".join(f"'{c}'" for c in cited)
    chunks = ask(f"select count(*) as n from public.chunks where id in ({listed})")
    if int(chunks[0]["n"]) != len(cited):
        problems.append(f"hosted has {chunks[0]['n']} of the {len(cited)} cited passages")
    return problems


def verify_hosted(rows: Sequence[Mapping[str, Any]], ask: Callable[[str], list[Row]]) -> list[str]:
    """The 10 cards on hosted are what was saved here (text, prompt version, checked)."""
    ids = ",".join(f"'{r['paper_id']}'" for r in rows)
    got = {
        str(r["paper_id"]): r
        for r in ask(
            "select paper_id, question, method, data, findings, limitations, prompt_version, "
            f"checked, citations from public.paper_cards where paper_id in ({ids})"
        )
    }
    problems: list[str] = []
    for row in rows:
        there = got.get(str(row["paper_id"]))
        if there is None:
            problems.append(f"{row['paper_id']}: no card on hosted")
            continue
        for name in (*FIELDS, "prompt_version", "checked"):
            if there.get(name) != row[name]:
                problems.append(f"{row['paper_id']}: {name} differs")
        theirs = there.get("citations")
        theirs = json.loads(theirs) if isinstance(theirs, str) else theirs
        if theirs != row["citations"]:
            problems.append(f"{row['paper_id']}: citations differ")
    return problems


def load_set() -> list[Chosen]:
    return demo_set(ev.load(ev.ROUND2), ev.load(ROUND3))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("action", choices=["sheet", "check", "apply", "verify", "undo"])
    parser.add_argument(
        "--approved", action="store_true", help="the owner wrote 'cards read and approved'"
    )
    args = parser.parse_args(argv)
    chosen = load_set()
    if args.action == "sheet":
        OUT.write_text(render_sheet(chosen, datetime.now().strftime("%Y-%m-%d %H:%M")))
        print(f"wrote {OUT}: {len(chosen)} cards, {sum(c.sentences() for c in chosen)} sentences")
        return 0
    rows = [row_of(c, datetime.now().astimezone().isoformat()) for c in chosen]

    def ask(sql: str) -> list[Row]:
        return hosted_query(sql, write=False)

    if args.action == "check":
        problems = check_rows(rows) + check_hosted(rows, ask)
    elif args.action == "verify":
        problems = verify_hosted(rows, ask)
    else:
        if not args.approved:
            print("STOP: pass --approved only after the owner wrote 'cards read and approved'")
            return 1
        problems = check_rows(rows) + check_hosted(rows, ask)
        if not problems:
            sql = (
                publish_sql(rows)
                if args.action == "apply"
                else undo_sql([str(r["paper_id"]) for r in rows])
            )
            hosted_query(sql, write=True)
            print(f"{args.action}: {len(rows)} cards")
            return 0
    for problem in problems:
        print(f"STOP: {problem}", file=sys.stderr)
    if not problems:
        print(f"ok: {len(rows)} cards, {sum(c.sentences() for c in chosen)} sentences")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

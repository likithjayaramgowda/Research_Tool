"""Mark the bibliography passages of the 30 demo papers on hosted (slice 3.1, D43).

    uv run python scripts/reference_flag_hosted.py list     # read-only: find them, save the ids
    uv run python scripts/reference_flag_hosted.py apply    # one transaction, writes hosted
    uv run python scripts/reference_flag_hosted.py verify   # the published answers are unchanged
    uv run python scripts/reference_flag_hosted.py undo     # sets exactly the same rows back

`list` finds the passages `reference_dry_run.newly_marked` finds, refuses if any published demo
answer cites one, and saves their ids (and a fingerprint of the 19 published answers) in
docs/demo/reference-flag-ids.json. `apply` and `undo` work only from that file. Each is a single
statement that fails, and so changes nothing, unless exactly the saved number of rows change.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from reference_dry_run import TOPICS, ids_in, newly_marked

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "evals")]
SAVED = ROOT / "docs" / "demo" / "reference-flag-ids.json"
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

Row = dict[str, Any]


def fingerprint(answers: Sequence[Mapping[str, Any]]) -> str:
    """One hash over every published answer (position, question, answer with its citations)."""
    ordered = sorted(answers, key=lambda a: int(a["position"]))
    blob = json.dumps(
        [[a["position"], a["question"], a["answer"]] for a in ordered], sort_keys=True
    )
    return hashlib.sha256(blob.encode()).hexdigest()


def cited_among(answers: Sequence[Mapping[str, Any]], ids: set[str]) -> set[str]:
    """The ids, out of `ids`, that any published answer cites."""
    return {i for a in answers for i in ids_in(a["answer"]) & ids}


def flag_sql(ids: Sequence[str], value: bool) -> str:
    """One statement: set is_reference on exactly these rows, or fail and change nothing."""
    bad = [i for i in ids if not _UUID.match(i)]
    if bad or not ids or len(set(ids)) != len(ids):
        raise ValueError("ids must be a non-empty list of distinct ids")
    new, old = ("true", "false") if value else ("false", "true")
    listed = ",".join(f"'{i}'" for i in ids)
    return (
        "do $$ declare n int; begin "
        f"update public.chunks set is_reference = {new} "
        f"where id in ({listed}) and is_reference = {old}; "
        "get diagnostics n = row_count; "
        f"if n <> {len(ids)} then "
        f"raise exception 'expected {len(ids)} rows to change, changed %', n; end if; "
        "end $$;"
    )


def check_saved(saved: Mapping[str, Any]) -> list[str]:
    """What is wrong with a saved file (empty when it is fit to apply from)."""
    raw: object = saved.get("ids")
    if not isinstance(raw, list) or not raw:
        return ["no ids saved"]
    ids = [str(i) if isinstance(i, str) else "" for i in cast("list[object]", raw)]
    problems: list[str] = []
    if saved.get("count") != len(ids):
        problems.append("count does not match the ids")
    if len(set(ids)) != len(ids):
        problems.append("duplicate ids")
    if not all(_UUID.match(i) for i in ids):
        problems.append("an id is not a uuid")
    if not saved.get("answers_sha256"):
        problems.append("no answers fingerprint")
    return problems


def find(hosted: Callable[[str], list[Row]]) -> tuple[list[Row], list[Row]]:
    """The newly marked passages on hosted, and the published answers (read-only)."""
    found: list[Row] = []
    for collection in TOPICS.values():
        for entry in hosted(
            "select p.id, p.title from public.papers p "
            f"where p.collection_id = '{collection}' and p.status = 'ready' order by p.title"
        ):
            chunks = hosted(
                "select k.id, k.paper_id, k.ordinal, k.page_start, k.is_reference, k.text "
                f"from public.chunks k where k.paper_id = '{entry['id']}' order by k.ordinal"
            )
            for row in newly_marked(chunks):
                found.append({**row, "title": entry["title"]})
    answers = hosted("select position, question, answer from public.demo_answers order by position")
    return found, answers


def hosted_query(sql: str, *, write: bool) -> list[Row]:
    """Run SQL on the linked hosted project; writes go only through `apply` and `undo`."""
    command = ["supabase", "db", "query", "--remote", sql, "--output-format", "json"]
    if write:
        command.append("--yes")
    else:
        command.append("--read-only")
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or done.stdout.strip())
    parsed: Any = json.loads(done.stdout or "{}")
    if isinstance(parsed, dict):
        parsed = cast("dict[str, Any]", parsed).get("rows", [])
    return cast("list[Row]", parsed) if isinstance(parsed, list) else []


def read_only(sql: str) -> list[Row]:
    return hosted_query(sql, write=False)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("action", choices=["list", "apply", "verify", "undo"])
    action = parser.parse_args(argv).action
    if action == "list":
        found, answers = find(read_only)
        ids = [str(r["id"]) for r in found]
        cited = cited_among(answers, set(ids))
        if cited:
            print(f"STOP: published answers cite {len(cited)} of them", file=sys.stderr)
            return 1
        if not ids:
            print("nothing to mark; the saved id list was left as it is", file=sys.stderr)
            return 0
        SAVED.write_text(
            json.dumps(
                {
                    "count": len(ids),
                    "answers": len(answers),
                    "answers_sha256": fingerprint(answers),
                    "ids": ids,
                    "where": [
                        {"id": str(r["id"]), "paper": r["title"], "ordinal": r["ordinal"]}
                        for r in found
                    ],
                },
                indent=1,
            )
            + "\n"
        )
        print(f"saved {len(ids)} ids, {len(answers)} answers fingerprinted, none cited")
        return 0
    saved = json.loads(SAVED.read_text())
    problems = check_saved(saved)
    if problems:
        print("STOP: " + "; ".join(problems), file=sys.stderr)
        return 1
    if action == "verify":
        answers = read_only(
            "select position, question, answer from public.demo_answers order by position"
        )
        same = fingerprint(answers) == saved["answers_sha256"] and len(answers) == saved["answers"]
        print("published answers unchanged" if same else "STOP: published answers differ")
        return 0 if same else 1
    hosted_query(flag_sql(saved["ids"], action == "apply"), write=True)
    print(f"{action}: {len(saved['ids'])} rows changed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

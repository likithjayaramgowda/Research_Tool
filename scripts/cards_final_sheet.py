"""The final reading sheet for the demo cards (slice 3.1, round 3): docs/demo/cards-final-sheet.md.

    uv run python scripts/cards_final_sheet.py [--verdicts drafts-verdicts.json]

Only the 10 RAG papers. Four keep their card@2 cards minus the sentences the owner removed (Making
RALMs Robust, Ragas, SelfCheckGPT, Who Validates); the other six are the new card@3 drafts. Each
sentence has a tick box, its full passages, the reviewer's verdict, and, for every checking model, a
line when the support check would remove it (shown, not applied). A field the owner removed is
marked "left out", not "not found". No model is asked: this only draws what the night run saved.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any, cast

sys.path[:0] = [str(Path(__file__).resolve().parent)]

import card_support_eval as ev  # noqa: E402
import demo_cards_sheet as sheet  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "demo" / "cards-final-sheet.md"
VERDICTS2 = ROOT / "docs" / "demo" / "cards-round2-verdicts.json"
#: The four papers that keep their card@2 cards, by the start of the title.
KEPT = ("Making Retrieval", "Ragas", "SelfCheckGPT", "Who Validates")
#: The six that were drafted again with card@3.
REDRAFTED = ("ARES", "Dense X", "RAGBench", "RAGChecker", "Self-RAG", "Seven Failure Points")

Row = dict[str, Any]


def _obj(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [_obj(x) for x in cast("list[object]", value)] if isinstance(value, list) else []


def starts(title: str, names: Sequence[str]) -> bool:
    return any(title.startswith(n) for n in names)


def without(reply: Mapping[str, Any], removed: set[str]) -> tuple[Row, dict[str, str]]:
    """The card minus the sentences with these ids (findings2 style), and where each kept sentence
    was before: {"findings.1": "findings.2"} maps the new place to the old one. A field the removal
    emptied is left out."""
    fields: Row = {}
    origin: dict[str, str] = {}
    left_out = [str(x) for x in cast("list[object]", reply.get("left_out") or [])]
    old_fields = _obj(reply.get("fields"))
    for name in ev.FIELD_NAMES:
        old = _rows(old_fields.get(name))
        kept = [(n, s) for n, s in enumerate(old, start=1) if f"{name}{n}" not in removed]
        fields[name] = [s for _n, s in kept]
        origin.update({f"{name}.{new}": f"{name}.{n}" for new, (n, _s) in enumerate(kept, start=1)})
        if old and not kept and name not in left_out:
            left_out.append(name)
    return {**reply, "fields": fields, "left_out": left_out}, origin


def check_notes(
    pid: str, results: Mapping[str, Mapping[str, Any]], origin: Mapping[str, str] | None = None
) -> dict[str, list[str]]:
    """For each sentence, one line per checking model that said not supported: "gpt-oss-20b would
    remove it: <reason>". Keys are the sheet's "field.n" (through `origin` when sentences moved)."""
    back = {old: new for new, old in (origin or {}).items()}
    notes: dict[str, list[str]] = {}
    for model, by_paper in results.items():
        for call in _rows(_obj(by_paper.get(pid)).get("calls")):
            for v in _rows(call.get("verdicts")):
                if v.get("supported"):
                    continue
                sid = str(v["id"])
                old = next(
                    (f"{f}.{sid[len(f) :]}" for f in ev.FIELD_NAMES if sid.startswith(f)), ""
                )
                key = back.get(old, old) if origin is not None else old
                if key:
                    notes.setdefault(key, []).append(
                        f"Support check ({ev.short(model)}) would remove it: {v.get('reason')}"
                    )
    return notes


def remap(verdicts: Mapping[str, str], origin: Mapping[str, str]) -> dict[str, str]:
    """The verdicts written for the old numbering, under the new one."""
    return {new: verdicts[old] for new, old in origin.items() if old in verdicts}


def head(when: str) -> str:
    return "\n".join(
        [
            "# Demo cards, final reading sheet (the 10 RAG papers)",
            "",
            f"Made {when}. Four cards keep their card@2 sentences, minus the 5 you removed (Making "
            "Retrieval-Augmented Language Models Robust, Ragas, SelfCheckGPT, Who Validates); the "
            "other six are new card@3 drafts (ARES, Dense X, RAGBench, RAGChecker, Self-RAG, Seven "
            "Failure Points). The exoplanet and remote-work cards are not part of this release.",
            "",
            "For each sentence: the box is for you, the passages are what it cites in full, the "
            "verdict is the reviewer's reading of the sentence against them (tables read cell by "
            "cell), and the **Support check** line says what a second model, shown only that "
            "sentence and its passages, would have removed. That line is shown, not applied.",
            "A field left empty by the writer says **EMPTY**; a field taken out says **LEFT OUT**.",
            "",
        ]
    )


def build(
    round2: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
    drafts: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
    verdicts2: Mapping[str, Mapping[str, str]],
    verdicts3: Mapping[str, Mapping[str, str]],
    measured: Mapping[str, Mapping[str, Any]],
    drafted: Mapping[str, Mapping[str, Any]],
    when: str,
) -> str:
    """The sheet: the four kept cards, then the six drafts."""
    cards: list[str] = []
    for topic, paper, reply in round2:
        title = str(paper["title"])
        if not starts(title, KEPT):
            continue
        pid = str(paper["id"])
        mine, origin = without(reply, ev.owner_removes(title))
        cards.append(
            sheet.render_card(
                topic,
                paper,
                mine,
                remap(verdicts2.get(pid, {}), origin),
                check_notes(pid, measured, origin),
            )
        )
    for topic, paper, reply in drafts:
        if not starts(str(paper["title"]), REDRAFTED):
            continue
        pid = str(paper["id"])
        cards.append(
            sheet.render_card(
                topic, paper, reply, verdicts3.get(pid, {}), check_notes(pid, drafted)
            )
        )
    return head(when) + "\n" + "\n\n".join(cards) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument(
        "--verdicts", type=Path, help="JSON: draft paper id -> {'findings.1': text}"
    )
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    verdicts3 = (
        cast("dict[str, dict[str, str]]", json.loads(args.verdicts.read_text()))
        if args.verdicts
        else {}
    )
    text = build(
        ev.load(ev.ROUND2),
        ev.load(ev.DRAFTS),
        cast("dict[str, dict[str, str]]", json.loads(VERDICTS2.read_text())),
        verdicts3,
        ev.saved_results("support-measure"),
        ev.saved_results("support-drafts"),
        datetime.now().strftime("%Y-%m-%d %H:%M"),
    )
    args.out.write_text(text)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

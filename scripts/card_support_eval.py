"""Measure the card support check on the owner's reading of the 75 card@2 sentences (round 3).

    uv run python scripts/card_support_eval.py measure   # night, real Groq, both models
    uv run python scripts/card_support_eval.py drafts    # night: the same check on the drafts
    uv run python scripts/card_support_eval.py report    # no model: write the measurement report

The owner read all 75 sentences of the card@2 cards and marked 19 to remove (they say something
their passage does not). A DIFFERENT model than the writer (gpt-oss-20b, qwen3.8-27b) is shown each
sentence with only the passages that sentence cites, without those verdicts, and says supported or
not. The rule, fixed before the run: a model is used if it catches at least 10 of the 19 and wrongly
removes at most 6 of the other 56; if both pass, the one that catches more; if neither, no check.
There is no second tuning round on the same 75.

Tokens go to the machine-wide eval ledger (evals/runner.py): at most 100K a model in any 24 hours,
and each model is paced to its per-minute allowance. Results are kept after every card, so a
stopped run carries on where it stopped.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from litlens_core.cards import (
    SUPPORT,
    SupportItem,
    SupportReply,
    decide,
    render_items,
    sentence_id,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "evals")]

Row = dict[str, Any]
#: The two checking models. The writer is gpt-oss-120b, so neither marks its own work.
MODELS = ("openai/gpt-oss-20b", "qwen/qwen3.8-27b")
ROUND2 = ROOT / "docs" / "demo" / "cards-round2-replies.json"
DRAFTS = ROOT / "evals" / ".cache" / "cards-round3-replies.json"
CACHE = ROOT / "evals" / ".cache"
REPORT = ROOT / "docs" / "demo" / "support-check-measure.md"
#: Passage text per call, in characters (about 4 to a token): keeps a call under the 7K input a
#: minute that qwen allows, with the instructions and the answer.
CALL_CHARS = 12_000
#: What one call may take, for the cap check: input about 5K, output at most 1.5K.
TOKENS_A_CALL = 7_000
MAX_OUTPUT_TOKENS = 2_000
#: The rule, fixed before the run.
MIN_CAUGHT = 10
MAX_WRONG = 6

#: The owner's 19 to remove, by the start of the paper's title and "field.place".
REMOVE: dict[str, tuple[str, ...]] = {
    "ARES": ("data.1", "findings.1"),
    "Dense X": ("findings.1",),
    "Ragas": ("method.2", "limitations.1"),
    "RAGBench": ("method.1", "method.2"),
    "RAGChecker": ("findings.1",),
    "Self-RAG": ("method.1", "method.2", "data.2"),
    "Seven Failure Points": ("method.1", "findings.2", "limitations.1"),
    "Who Validates": ("data.2",),
    "A first look at rocky": ("method.1", "findings.1", "findings.2", "limitations.1"),
}
FIELD_NAMES = ("question", "method", "data", "findings", "limitations")


def _obj(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _rows(value: object) -> list[dict[str, Any]]:
    return [_obj(x) for x in cast("list[object]", value)] if isinstance(value, list) else []


def short(model: str) -> str:
    """gpt-oss-20b, qwen3.8-27b: for file names and the report."""
    return model.rsplit("/", 1)[-1]


# ── the pure parts ──────────────────────────────────────────────────────────────────────────
def card_items(reply: Mapping[str, Any]) -> list[SupportItem]:
    """Every sentence of a saved card with only the passages it cites (numbered as the card's
    passage list numbers them)."""
    by_chunk = {
        str(s["chunk_id"]): (number, str(s["text"]))
        for number, s in enumerate(_rows(reply.get("sources")), start=1)
    }
    fields = _obj(reply.get("fields"))
    items: list[SupportItem] = []
    for name in FIELD_NAMES:
        for position, sentence in enumerate(_rows(fields.get(name)), start=1):
            cited = [
                by_chunk[str(c)]
                for c in cast("list[object]", sentence.get("citations") or [])
                if str(c) in by_chunk
            ]
            items.append(
                SupportItem(sentence_id(name, position), str(sentence["text"]), tuple(cited))
            )
    return items


def size(item: SupportItem) -> int:
    return len(item.text) + sum(len(t) for _n, t in item.passages)


def split_items(items: Sequence[SupportItem], budget: int = CALL_CHARS) -> list[list[SupportItem]]:
    """Groups of sentences, each group's text within the budget (a group has at least one)."""
    groups: list[list[SupportItem]] = []
    used = 0
    for item in items:
        if not groups or used + size(item) > budget:
            groups.append([])
            used = 0
        groups[-1].append(item)
        used += size(item)
    return groups


def owner_removes(title: str) -> set[str]:
    """The sentence ids (findings2 style) the owner marked for removal in this card."""
    for start, places in REMOVE.items():
        if title.startswith(start):
            return {p.replace(".", "") for p in places}
    return set()


@dataclass(frozen=True)
class Score:
    #: Ids ("<paper id>:findings2") of the 19 the model took out, and of the ones it missed.
    caught: tuple[str, ...]
    missed: tuple[str, ...]
    #: Good sentences it took out.
    wrong: tuple[str, ...]
    kept: int

    @property
    def passes(self) -> bool:
        return len(self.caught) >= MIN_CAUGHT and len(self.wrong) <= MAX_WRONG


def score(removed: set[str], should: set[str], everything: set[str]) -> Score:
    """How a model's removals compare with the owner's. All ids are global ("paper:findings2")."""
    good = everything - should
    return Score(
        tuple(sorted(removed & should)),
        tuple(sorted(should - removed)),
        tuple(sorted(removed & good)),
        len(good),
    )


def choose(scores: Mapping[str, Score]) -> str | None:
    """The model to use by the fixed rule: of those that pass, the one that catches more."""
    passing = {m: s for m, s in scores.items() if s.passes}
    if not passing:
        return None
    return max(passing, key=lambda m: (len(passing[m].caught), -len(passing[m].wrong)))


def removed_ids(results: Mapping[str, Any]) -> set[str]:
    """Global ids of every sentence a model said was not supported, from its saved results."""
    out: set[str] = set()
    for paper_id, entry in results.items():
        for call in _rows(_obj(entry).get("calls")):
            for v in _rows(call.get("verdicts")):
                if not v.get("supported"):
                    out.add(f"{paper_id}:{v['id']}")
    return out


def failed_calls(results: Mapping[str, Any]) -> list[str]:
    """What went wrong, per paper, in the saved results (an error instead of verdicts)."""
    return [
        f"{paper_id}: {call['error']}"
        for paper_id, entry in results.items()
        for call in _rows(_obj(entry).get("calls"))
        if call.get("error")
    ]


def render_report(
    cards: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
    results: Mapping[str, Mapping[str, Any]],
    when: str,
) -> str:
    """The measurement, for the owner: the rule, the numbers, every miss and every wrong removal."""
    text: dict[str, str] = {}
    title: dict[str, str] = {}
    should: set[str] = set()
    for _t, paper, reply in cards:
        pid = str(paper["id"])
        title[pid] = str(paper["title"])
        for item in card_items(reply):
            text[f"{pid}:{item.id}"] = item.text
        should |= {f"{pid}:{i}" for i in owner_removes(str(paper["title"]))}
    everything = set(text)
    scores = {m: score(removed_ids(results.get(m, {})), should, everything) for m in MODELS}
    out = [
        "# Card support check: measured on the 75 card@2 sentences",
        "",
        f"Run {when}. The checking model sees each sentence with only the passages it cites, never "
        "the owner's verdicts. The writer is gpt-oss-120b.",
        f"Rule, fixed before the run: use a model that catches at least {MIN_CAUGHT} of the "
        f"{len(should)} and wrongly removes at most {MAX_WRONG} of the "
        f"{len(everything) - len(should)} good ones; if both pass, the one that "
        "catches more; if neither, no check. No second tuning round on the same 75.",
        "",
        "| Model | Caught | Wrongly removed | Passes | Tokens a card | Seconds a card |",
        "|---|---|---|---|---|---|",
    ]
    for m in MODELS:
        s = scores[m]
        calls = [c for e in results.get(m, {}).values() for c in _rows(_obj(e).get("calls"))]
        n = max(len(results.get(m, {})), 1)
        spent = sum(int(c.get("tokens_in", 0)) + int(c.get("tokens_out", 0)) for c in calls)
        secs = sum(float(c.get("seconds", 0)) for c in calls)
        out.append(
            f"| {short(m)} | {len(s.caught)} of {len(should)} | {len(s.wrong)} of {s.kept} | "
            f"{'yes' if s.passes else 'no'} | {spent // n} | {secs / n:.1f} |"
        )
    chosen = choose(scores)
    out += [
        "",
        f"**Decision by the rule: {short(chosen) if chosen else 'no check is added'}.**",
        "",
    ]
    for m in MODELS:
        s = scores[m]
        reasons = {
            f"{pid}:{v['id']}": str(v.get("reason", ""))
            for pid, e in results.get(m, {}).items()
            for call in _rows(_obj(e).get("calls"))
            for v in _rows(call.get("verdicts"))
        }

        def line(gid: str, reasons: Mapping[str, str] = reasons) -> str:
            pid, sid = gid.split(":")
            why = reasons.get(gid)
            return f"- {title[pid][:40]}, {sid}: {text[gid]}" + (f" (model: {why})" if why else "")

        out += [f"## {short(m)}", ""]
        errors = failed_calls(results.get(m, {}))
        if errors:
            out += ["Calls that failed:", *[f"- {e}" for e in errors], ""]
        out += ["Missed (the owner removed it, the model kept it):", *map(line, s.missed), ""]
        out += ["Wrongly removed (the owner kept it):", *map(line, s.wrong), ""]
    return "\n".join(out) + "\n"


# ── the I/O part (needs Groq, at night) ─────────────────────────────────────────────────────
@dataclass
class Run:
    key: str
    ledger: Any
    pacer: Any
    cap: int
    asked: int = 0
    now: Callable[[], float] = time.monotonic
    #: How to get a client for one model; tests give a scripted one.
    make_client: Callable[[str], Any] | None = None

    def client(self, model: str) -> Any:  # noqa: ANN401 (an LLMClient; imported late)
        if self.make_client is not None:
            return self.make_client(model)
        from litlens_core.llm import GroqProvider, LLMClient

        return LLMClient(GroqProvider(self.key), [model], max_wait_s=90)

    def room(self, model: str) -> bool:
        return self.ledger.used().get(model, 0) + TOKENS_A_CALL <= self.cap


def check_cards(
    cards: Sequence[tuple[str, Mapping[str, Any], Mapping[str, Any]]],
    model: str,
    path: Path,
    run: Run,
) -> bool:
    """Ask one model about every card, saving after each. False if the cap stopped it."""
    from litlens_core.llm.errors import LLMError

    client = run.client(model)
    saved: dict[str, Any] = json.loads(path.read_text()) if path.exists() else {}
    for _topic, paper, reply in cards:
        pid = str(paper["id"])
        if pid in saved and not failed_calls({pid: saved[pid]}):
            continue
        calls: list[Row] = []
        for group in split_items(card_items(reply)):
            if not run.room(model):
                print(f"stopped: the cap leaves no room for {short(model)}")
                return False
            run.pacer.wait(model)
            started = time.monotonic()
            try:
                done = client.structured(
                    SUPPORT,
                    SupportReply,
                    max_tokens=MAX_OUTPUT_TOKENS,
                    title=str(paper["title"]),
                    items=render_items(group),
                )
            except LLMError as error:
                calls.append({"error": f"{type(error).__name__}: {error}"})
                continue
            used = done.usage.input_tokens + done.usage.output_tokens
            run.pacer.spent(model, used)
            decided = decide(group, done.output)
            calls.append(
                {
                    "tokens_in": done.usage.input_tokens,
                    "tokens_out": done.usage.output_tokens,
                    "seconds": round(time.monotonic() - started, 1),
                    "verdicts": [
                        {"id": i, "supported": ok, "reason": why}
                        for i, (ok, why) in decided.items()
                    ],
                }
            )
        saved[pid] = {"calls": calls}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(saved, indent=1))
        print(f"{short(model)}: {str(paper['title'])[:40]}: {len(calls)} call(s)", flush=True)
    return True


def load(path: Path) -> list[tuple[str, Row, Row]]:
    return [(str(t), cast(Row, p), cast(Row, r)) for t, p, r in json.loads(path.read_text())]


def saved_results(prefix: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for m in MODELS:
        p = CACHE / f"{prefix}-{short(m)}.json"
        out[m] = json.loads(p.read_text()) if p.exists() else {}
    return out


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("action", choices=["measure", "drafts", "report"])
    action = parser.parse_args(argv).action
    cards = load(ROUND2)
    if action == "report":
        REPORT.write_text(
            render_report(
                cards, saved_results("support-measure"), datetime.now().strftime("%Y-%m-%d")
            )
        )
        print(f"wrote {REPORT}")
        return 0
    hour = datetime.now().hour
    if not (hour >= 23 or hour < 7):
        print("this uses Groq, so it runs at night (11 pm to 7 am)")
        return 2
    key = os.environ.get("GROQ_API_KEY", "")
    if not key:
        print("GROQ_API_KEY is not set")
        return 2
    import runner

    ledger = runner.Ledger(runner.default_ledger_path())
    pacer = runner.Pacer(ledger=ledger)
    run = Run(key, ledger, pacer, runner.MAX_TOKENS_A_RUN)
    source, prefix = (
        (cards, "support-measure") if action == "measure" else (load(DRAFTS), "support-drafts")
    )
    done = True
    for model in MODELS:
        done &= check_cards(source, model, CACHE / f"{prefix}-{short(model)}.json", run)
    if action == "measure":
        REPORT.write_text(
            render_report(cards, saved_results(prefix), datetime.now().strftime("%Y-%m-%d"))
        )
        print(f"wrote {REPORT}")
    return 0 if done else 1


if __name__ == "__main__":
    raise SystemExit(main())

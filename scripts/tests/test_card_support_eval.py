"""The support-check measurement (round 3): the owner's list against the real card@2 replies, the
fixed rule, and the report. No model is asked."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]

import card_support_eval as ev  # noqa: E402

from litlens_core.cards import SupportItem  # noqa: E402

CARDS = ev.load(ev.ROUND2)


def all_items() -> dict[str, tuple[str, SupportItem]]:
    return {
        f"{p['id']}:{i.id}": (str(p["title"]), i) for _t, p, r in CARDS for i in ev.card_items(r)
    }


def test_there_are_75_sentences_and_the_owner_marked_19_that_all_exist() -> None:
    items = all_items()
    assert len(items) == 75
    should = {f"{p['id']}:{i}" for _t, p, _r in CARDS for i in ev.owner_removes(str(p["title"]))}
    assert len(should) == 19 and should <= set(items)


def test_every_sentence_comes_with_the_passages_it_cites() -> None:
    for _title, item in all_items().values():
        assert item.passages, item.id
        assert all(text for _n, text in item.passages)


def test_a_call_stays_inside_the_budget_and_no_sentence_is_lost_or_doubled() -> None:
    for _t, _p, reply in CARDS:
        items = ev.card_items(reply)
        groups = ev.split_items(items)
        assert [i.id for g in groups for i in g] == [i.id for i in items]
        for group in groups:
            # A group is within the budget unless it is a single, very large sentence.
            assert len(group) == 1 or sum(ev.size(i) for i in group) <= ev.CALL_CHARS


def test_the_largest_call_fits_a_minute_of_the_smallest_allowance() -> None:
    biggest = max(
        sum(ev.size(i) for i in g) for _t, _p, r in CARDS for g in ev.split_items(ev.card_items(r))
    )
    # characters to tokens, plus the answer and the instructions
    assert biggest / 4 + ev.MAX_OUTPUT_TOKENS + 700 < 7_000


def test_the_budget_splits_a_long_card_into_two_calls() -> None:
    big = [SupportItem(f"findings{i}", "x" * 10, ((1, "p" * 9_000),)) for i in (1, 2)]
    assert [len(g) for g in ev.split_items(big)] == [1, 1]
    assert [len(g) for g in ev.split_items(big[:1])] == [1]
    assert ev.split_items([]) == []


def test_the_score_counts_catches_misses_and_wrong_removals() -> None:
    everything = {"a", "b", "c", "d", "e"}
    should = {"a", "b"}
    s = ev.score({"a", "c"}, should, everything)
    assert (s.caught, s.missed, s.wrong, s.kept) == (("a",), ("b",), ("c",), 3)


def test_the_rule_is_ten_caught_and_at_most_six_wrong() -> None:
    def made(caught: int, wrong: int) -> ev.Score:
        return ev.Score(
            tuple(f"c{i}" for i in range(caught)), (), tuple(f"w{i}" for i in range(wrong)), 56
        )

    assert made(10, 6).passes
    assert not made(9, 0).passes
    assert not made(19, 7).passes


def test_of_two_passing_models_the_one_that_catches_more_is_chosen() -> None:
    a, b = "openai/gpt-oss-20b", "qwen/qwen3.8-27b"
    good = ev.Score(tuple(str(i) for i in range(12)), (), ("w",), 56)
    better = ev.Score(tuple(str(i) for i in range(15)), (), ("w",) * 5, 56)
    bad = ev.Score((), (), (), 56)
    assert ev.choose({a: good, b: better}) == b
    assert ev.choose({a: good, b: bad}) == a
    assert ev.choose({a: bad, b: bad}) is None


def results(unsupported: dict[str, list[str]]) -> dict[str, Any]:
    return {
        pid: {
            "calls": [
                {
                    "tokens_in": 100,
                    "tokens_out": 10,
                    "seconds": 2.0,
                    "verdicts": [{"id": i, "supported": False, "reason": "no"} for i in ids]
                    + [{"id": "zzz9", "supported": True, "reason": "ok"}],
                }
            ]
        }
        for pid, ids in unsupported.items()
    }


def test_removed_ids_are_global_and_only_the_unsupported() -> None:
    assert ev.removed_ids(results({"p1": ["method1", "data2"]})) == {"p1:method1", "p1:data2"}
    assert ev.removed_ids({}) == set()


def test_failed_calls_are_listed_with_their_paper() -> None:
    saved: dict[str, Any] = {"p1": {"calls": [{"error": "RateLimited: slow"}, {"verdicts": []}]}}
    assert ev.failed_calls(saved) == ["p1: RateLimited: slow"]


def test_the_report_gives_the_rule_both_models_and_every_miss_and_wrong_removal() -> None:
    first = CARDS[0]
    pid = str(first[1]["id"])
    ours = ev.owner_removes(str(first[1]["title"]))
    assert ours  # ARES has two the owner removed
    keep = next(i.id for i in ev.card_items(first[2]) if i.id not in ours)
    one = sorted(ours)[0]
    saved = {ev.MODELS[0]: results({pid: [one, keep]}), ev.MODELS[1]: {}}
    text = ev.render_report(CARDS, saved, "2026-12-30")
    assert "catches at least 10 of the 19" in text and "wrongly removes at most 6 of the 56" in text
    assert "| gpt-oss-20b | 1 of 19 | 1 of 56 | no |" in text
    assert "Decision by the rule: no check is added" in text
    assert "Missed (the owner removed it, the model kept it)" in text
    wrong_part = text.split("Wrongly removed (the owner kept it):")[1].split("## ")[0]
    assert "(model: no)" in wrong_part and keep in wrong_part
    missed_part = text.split("Missed (the owner removed it, the model kept it):")[1].split(
        "Wrongly"
    )[0]
    assert one not in missed_part and len(missed_part.strip().splitlines()) == 18


# ── the loop that asks a model, with a scripted one ─────────────────────────────────────────
import json  # noqa: E402
import re  # noqa: E402
from collections.abc import Iterator  # noqa: E402

import pytest  # noqa: E402

from litlens_core.llm import LLMClient, Request  # noqa: E402
from litlens_core.llm.errors import ProviderUnavailableError  # noqa: E402
from litlens_core.llm.types import Completion, StreamEvent, Usage  # noqa: E402


class Scripted:
    """A model that says every sentence is supported except the ids it is told to doubt."""

    def __init__(self, doubt: set[str], fail_first: bool = False) -> None:
        self.doubt = doubt
        self.fail_first = fail_first
        self.asked: list[str] = []

    def complete(self, request: Request) -> Completion:
        if self.fail_first:
            self.fail_first = False
            raise ProviderUnavailableError("down")
        user = request.messages[-1].content
        self.asked.append(user)
        ids = re.findall(r"^Sentence (\w+):", user, flags=re.M)
        body = {
            "verdicts": [
                {
                    "id": i,
                    "supported": i not in self.doubt,
                    "reason": "doubted" if i in self.doubt else "ok",
                }
                for i in ids
            ]
        }
        return Completion(json.dumps(body), Usage(500, 50))

    def stream(self, request: Request) -> Iterator[StreamEvent]:
        raise NotImplementedError


class Quiet:
    """A pacer and a ledger that wait for nothing."""

    def __init__(self) -> None:
        self.spent_by: dict[str, int] = {}

    def wait(self, model: str) -> None:
        pass

    def spent(self, model: str, tokens: int) -> None:
        self.spent_by[model] = self.spent_by.get(model, 0) + tokens

    def used(self) -> dict[str, int]:
        return self.spent_by


def run_with(model: Scripted, cap: int = 100_000) -> tuple[ev.Run, Quiet]:
    quiet = Quiet()
    run = ev.Run(
        "key", quiet, quiet, cap, make_client=lambda m: LLMClient(model, [m], sleep=lambda _s: None)
    )
    return run, quiet


def test_every_card_is_asked_about_and_saved_with_tokens_seconds_and_verdicts(
    tmp_path: Path,
) -> None:
    scripted = Scripted({"findings1"})
    run, quiet = run_with(scripted)
    path = tmp_path / "r.json"
    assert ev.check_cards(CARDS[:2], ev.MODELS[0], path, run)
    saved = json.loads(path.read_text())
    assert set(saved) == {str(p["id"]) for _t, p, _r in CARDS[:2]}
    entry = next(iter(saved.values()))
    assert entry["calls"][0]["tokens_in"] == 500 and "seconds" in entry["calls"][0]
    assert quiet.spent_by[ev.MODELS[0]] == 550 * sum(len(e["calls"]) for e in saved.values())
    # The model is never shown the owner's verdicts, only sentences and their passages.
    assert all("remove" not in q.lower().split("passages it cites")[0] for q in scripted.asked[:1])


def test_a_finished_card_is_not_asked_again_when_the_run_carries_on(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    run, _ = run_with(Scripted(set()))
    ev.check_cards(CARDS[:1], ev.MODELS[0], path, run)
    again = Scripted(set())
    run2, _ = run_with(again)
    ev.check_cards(CARDS[:2], ev.MODELS[0], path, run2)
    pid1 = str(CARDS[0][1]["title"])[:20]
    assert len(again.asked) >= 1 and all(pid1 not in q for q in again.asked)
    assert len(json.loads(path.read_text())) == 2


def test_a_failed_call_is_saved_as_an_error_and_asked_again_next_time(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    run, _ = run_with(Scripted(set(), fail_first=True))
    ev.check_cards(CARDS[:1], ev.MODELS[0], path, run)
    first = json.loads(path.read_text())
    assert ev.failed_calls(first)
    run2, _ = run_with(Scripted(set()))
    ev.check_cards(CARDS[:1], ev.MODELS[0], path, run2)
    assert not ev.failed_calls(json.loads(path.read_text()))


def test_the_run_stops_before_a_call_that_could_take_the_model_over_its_cap(tmp_path: Path) -> None:
    scripted = Scripted(set())
    run, quiet = run_with(scripted, cap=ev.TOKENS_A_CALL + 100)
    quiet.spent_by[ev.MODELS[0]] = 200
    assert ev.check_cards(CARDS, ev.MODELS[0], tmp_path / "r.json", run) is False
    assert scripted.asked == []


@pytest.mark.parametrize("model", ev.MODELS)
def test_both_checking_models_differ_from_the_writer(model: str) -> None:
    assert model != "openai/gpt-oss-120b"

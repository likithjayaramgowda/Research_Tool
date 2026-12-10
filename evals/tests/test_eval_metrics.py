"""The scoring, on answers small enough to add up by hand."""

from typing import Any

import pytest

import metrics
from golden import Item


def item(item_id: str, kind: str = "what") -> Item:
    return Item(item_id, kind, "q?", None, ())


def record(item_id: str, status: str = "answered", **changes: Any) -> dict[str, Any]:
    return {
        "id": item_id,
        "question": "q?",
        "status": status,
        "sentences": [],
        "passages": {},
        "not_covered": None,
        "sources_sent": 10,
        "model": "m",
        "usage": {"input_tokens": 100, "output_tokens": 10},
        "first_delta_s": 1.0,
        **changes,
    }


def test_share_of_nothing_is_not_zero() -> None:
    assert metrics.share(0, 0) is None
    assert metrics.share(2, 3) == 0.667


def test_recall_counts_passages_and_complete_questions_apart() -> None:
    got: dict[str, dict[str, Any]] = {
        "A01": {"found": [True]},
        "A33": {"found": [True, False]},
        "U01": {"found": []},
    }
    assert metrics.recall(got) == {
        "recall": 0.667,
        "gold_passages": 3,
        "complete": 0.5,
        "questions": 2,
        "missed": ["A33"],
    }


def test_the_sweep_says_what_each_threshold_would_refuse() -> None:
    items = [item("A01"), item("U01", "near-miss"), item("U09", "off-topic")]
    best = {"A01": 0.86, "U01": 0.88, "U09": None}
    low, high = metrics.threshold_sweep(items, best, [0.85, 0.87])
    assert low == {
        "threshold": 0.85,
        "answerable_refused": [],
        "near-miss": "0/1",
        "off-topic": "1/1",
        "false-premise": "0/0",
    }
    assert high["answerable_refused"] == ["A01"]
    assert high["near-miss"] == "0/1"


@pytest.mark.parametrize(
    ("status", "sent", "where"),
    [
        ("answered", 10, "answered"),
        ("no_evidence", 0, "search"),
        ("no_evidence", 10, "model"),
        ("unverified", 10, "checks"),
    ],
)
def test_how_refused(status: str, sent: int, where: str) -> None:
    assert metrics.how_refused({"status": status, "sources_sent": sent}) == where


def test_summary_adds_up() -> None:
    answered = record(
        "A01",
        sentences=[{"text": "a", "cites": [1, 2]}, {"text": "b", "cites": [3]}],
        verdicts=[
            {"verdict": "supported", "supporting": [1]},
            {"verdict": "partly", "supporting": [3]},
        ],
    )
    records = {
        "A01": answered,
        "A02": record("A02", "no_evidence", first_delta_s=None),
        "U01": record("U01", "no_evidence", not_covered="n", note_answers=True, first_delta_s=3.0),
        "U09": record("U09", "no_evidence", sources_sent=0, model=None, usage=None,
                      first_delta_s=None),
        "U15": record(
            "U15",
            first_delta_s=2.0,
            corrects_premise=True,
            sentences=[{"text": "It does not.", "cites": [1]}],
            verdicts=[{"verdict": "supported", "supporting": [1]}],
        ),
    }  # fmt: skip
    items = [
        item("A01"),
        item("A02"),
        item("A03"),  # never run, so not counted
        item("U01", "near-miss"),
        item("U09", "off-topic"),
        item("U15", "false-premise"),
    ]
    got = metrics.summary(items, records)
    assert got["questions"] == 5
    assert (got["answered_of_answerable"], got["wrongly_refused"]) == (0.5, ["A02"])
    assert (got["faithfulness"], got["faithfulness_with_partly"]) == (0.5, 1.0)
    assert (got["citation_accuracy"], got["sentences_judged"]) == (0.667, 2)
    assert (got["abstention"], got["abstention_strict"]) == (1.0, 0.667)
    assert got["abstention_by_kind"] == {
        "near-miss": "1/1",
        "off-topic": "1/1",
        "false-premise": "0/1",
    }
    assert got["refused_by"] == {"answered": 1, "model": 1, "search": 1}
    assert got["answered_anyway"] == ["U15"]
    assert (got["premise_corrected"], got["premise_corrected_unsupported"]) == (["U15"], [])
    assert (got["notes"], got["notes_that_answer"]) == (1, ["U01"])
    assert (got["first_token_median_s"], got["first_token_worst_s"]) == (2.0, 3.0)
    assert (got["input_tokens"], got["output_tokens"]) == (400, 40)
    assert got["models"] == {"m": 4}


CORRECTIONS: list[tuple[list[list[int]], list[str], bool]] = [
    ([[1]], ["supported"], True),
    ([[1], [2]], ["supported", "supported"], True),
    ([[1], [2]], ["supported", "partly"], False),
    ([[1]], ["unsupported"], False),
    ([[]], ["supported"], False),
    ([], [], False),
]


@pytest.mark.parametrize(("cites", "verdicts", "counts"), CORRECTIONS)
def test_a_correction_counts_only_when_cited_and_supported(
    cites: list[list[int]], verdicts: list[str], counts: bool
) -> None:
    answer = record(
        "U15",
        corrects_premise=True,
        sentences=[{"text": "s", "cites": c} for c in cites],
        verdicts=[{"verdict": v, "supporting": []} for v in verdicts],
    )
    assert metrics.cited_and_supported(answer) is counts
    got = metrics.summary([item("U15", "false-premise")], {"U15": answer})
    assert (got["abstention"], got["abstention_strict"]) == (1.0 if counts else 0.0, 0.0)


def test_summary_of_nothing() -> None:
    got = metrics.summary([], {})
    assert (got["faithfulness"], got["abstention"], got["first_token_median_s"]) == (None,) * 3


def test_the_hand_check_sheet_spreads_its_picks_and_shows_the_passages() -> None:
    records = {
        f"A{n:02}": record(
            f"A{n:02}",
            sentences=[{"text": f"Sentence {n}.", "cites": [1]}],
            passages={"1": f"Passage text {n}"},
            verdicts=[{"verdict": "supported", "supporting": [1]}],
        )
        for n in range(1, 9)
    }
    records["U01"] = record("U01", "no_evidence")  # nothing to check
    sheet = metrics.hand_check_sheet(records, 4)
    assert [line[3:6] for line in sheet.splitlines() if line.startswith("## ")] == [
        "A01",
        "A03",
        "A05",
        "A07",
    ]
    assert "Passage text 3" in sheet
    assert "Judge: **supported**, supported by [1]. Person: " in sheet

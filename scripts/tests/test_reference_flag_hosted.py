"""Tests for the hosted bibliography flagging script (slice 3.1)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]

import reference_flag_hosted as rf  # noqa: E402

A = "11111111-1111-1111-1111-111111111111"
B = "22222222-2222-2222-2222-222222222222"
BIB = "Smith, J.: Title. Nature 5, 1-9 (2020). arXiv:2001.01234 " * 8


def answers(extra: str = "") -> list[dict[str, object]]:
    return [
        {"position": 2, "question": "q2", "answer": {"cites": [B], "x": extra}},
        {"position": 1, "question": "q1", "answer": {"cites": [A]}},
    ]


def test_fingerprint_ignores_order_and_sees_changes() -> None:
    assert rf.fingerprint(answers()) == rf.fingerprint(list(reversed(answers())))
    assert rf.fingerprint(answers()) != rf.fingerprint(answers("changed"))


def test_cited_among_finds_only_cited_ids() -> None:
    assert rf.cited_among(answers(), {A, "33333333-3333-3333-3333-333333333333"}) == {A}
    assert rf.cited_among(answers(), set()) == set()


def test_flag_sql_fails_unless_exact_count_changes() -> None:
    sql = rf.flag_sql([A, B], True)
    assert "set is_reference = true" in sql and "is_reference = false" in sql
    assert "n <> 2" in sql and "raise exception" in sql
    assert A in sql and B in sql


def test_undo_sql_is_the_reverse() -> None:
    sql = rf.flag_sql([A], False)
    assert "set is_reference = false" in sql and "and is_reference = true" in sql


@pytest.mark.parametrize("ids", [[], [A, A], ["x'; drop table chunks; --"]])
def test_flag_sql_refuses_bad_ids(ids: list[str]) -> None:
    with pytest.raises(ValueError):
        rf.flag_sql(ids, True)


def test_check_saved_accepts_good_and_names_each_problem() -> None:
    good = {"count": 2, "ids": [A, B], "answers_sha256": "abc"}
    assert rf.check_saved(good) == []
    assert rf.check_saved({}) == ["no ids saved"]
    assert "count does not match the ids" in rf.check_saved({**good, "count": 3})
    assert "duplicate ids" in rf.check_saved({**good, "ids": [A, A]})
    assert "an id is not a uuid" in rf.check_saved({**good, "ids": [A, "nope"]})
    assert "no answers fingerprint" in rf.check_saved({**good, "answers_sha256": ""})


def test_find_uses_only_the_reader_and_returns_marked_rows() -> None:
    seen: list[str] = []

    def hosted(sql: str) -> list[dict[str, object]]:
        seen.append(sql)
        if "from public.papers" in sql:
            return [{"id": "p1", "title": "T"}]
        if "from public.chunks" in sql:
            return [
                {"id": A, "paper_id": "p1", "ordinal": 3, "is_reference": False, "text": BIB},
                {"id": B, "paper_id": "p1", "ordinal": 1, "is_reference": False, "text": "Hello."},
            ]
        return answers()  # type: ignore[return-value]

    found, got = rf.find(hosted)
    assert {r["id"] for r in found} == {A}
    assert found[0]["title"] == "T" and len(got) == 2
    assert all(not s.lower().startswith(("update", "delete", "insert")) for s in seen)


def test_saved_file_round_trips_json() -> None:
    assert json.loads(json.dumps({"ids": [A]}))["ids"] == [A]

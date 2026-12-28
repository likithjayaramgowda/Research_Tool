"""The chunker-v1 header experiment: what each variant does to the local database."""

# Test fakes are lambdas, which strict mode cannot type.
# pyright: reportUnknownLambdaType=false, reportUnknownArgumentType=false
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

import json
from pathlib import Path
from typing import Any

import header_experiment as experiment
import header_vectors
import pytest

import corpus

PAPERS: list[dict[str, Any]] = [{"id": "p1", "title": "Ragas"}]
CHUNKS: list[dict[str, Any]] = [
    {"id": "c1", "paper_id": "p1", "section": "3 Results", "text": "a"},
    {"id": "c2", "paper_id": "p1", "section": "Data Availability", "text": "b"},
]


def test_only_end_matter_sections_are_picked() -> None:
    assert experiment.end_matter_ids(PAPERS, CHUNKS) == ["c2"]


def test_a_gold_passage_found_before_and_missed_now_is_lost() -> None:
    before = {"found": {"A01": [True, True], "A02": [False]}}
    after = {"found": {"A01": [True, False], "A02": [True]}}
    assert experiment.lost(before, after) == ["A01#2"]
    assert experiment.lost(after, before) == ["A02#1"]


@pytest.fixture
def local(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    loaded: list[str] = []
    monkeypatch.setattr(corpus, "load", lambda: loaded.append("load"))
    monkeypatch.setattr(corpus, "read", lambda: (PAPERS, CHUNKS))
    vectors = tmp_path / "v.json"
    vectors.write_text(json.dumps({"c1": [0.5, 0.25], "c2": [1.0, 2.0]}))
    monkeypatch.setattr(header_vectors, "OUT", vectors)
    return loaded


def sql_for(variant: str) -> str:
    seen: list[str] = []
    changed = experiment.set_up(variant, seen.append)  # type: ignore[arg-type]
    assert changed["flagged"] == ([] if variant == "a" else ["c2"])
    return "\n".join(seen)


def test_today_changes_nothing_but_reloads_production_as_it_is(local: list[str]) -> None:
    assert sql_for("a") == "begin;\ncommit;" and local == ["load"]


def test_flagging_alone_flags_the_end_matter_chunk_only(local: list[str]) -> None:
    sql = sql_for("b")
    assert "set is_reference = true where id in ('c2')" in sql
    assert "set header" not in sql and "set embedding" not in sql


def test_the_header_variants_fill_the_column_and_or_the_vectors(local: list[str]) -> None:
    keyword, meaning, both = sql_for("c"), sql_for("d"), sql_for("e")
    assert "Ragas \\u2014 Results" in keyword and "set embedding" not in keyword
    assert "[0.5,0.25]" in meaning and "set header" not in meaning
    assert "set header" in both and "set embedding" in both


def test_every_variant_is_listed_with_what_it_turns_on() -> None:
    assert experiment.VARIANTS["a"] == (False, False, False)
    assert experiment.VARIANTS["e"] == (True, True, True)


def test_cosine_is_one_for_the_same_direction_and_zero_for_square_ones() -> None:
    assert header_vectors.cosine([1.0, 2.0], [2.0, 4.0]) == pytest.approx(1.0)
    assert header_vectors.cosine([1.0, 0.0], [0.0, 1.0]) == 0.0


def test_a_stored_vector_is_read_from_its_text_form_or_as_it_is() -> None:
    assert header_vectors.stored("[1,2.5]") == [1.0, 2.5]
    assert header_vectors.stored([1.0]) == [1.0]

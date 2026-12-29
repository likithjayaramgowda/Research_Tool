"""The pure parts of the bibliography dry run (slice 3.1)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from reference_dry_run import (  # noqa: E402
    count_hits,
    ids_in,
    newly_marked,
    render,
    search_sql,
)

ENTRIES = (
    "69-72 (2016). J de Wit, et al., Atmospheric reconnaissance of the habitable-zone planets "
    "orbiting TRAPPIST-1. Nat. Astron. 1, 1-7 (2017). LJ Garcia, et al., HST/WFC3 transmission "
    "spectroscopy of the cold rocky planet. Astron. Astrophys. 665, A1 (2022). R Hu, F Gaillard, "
    "Narrow Loophole for atmospheres. ApJ 886, 142 (2019). KJ Zahnle, The Cosmic Shoreline. "
    "Astrophys. J. 843, 122 (2017)."
)
A, B = "aaaaaaaa-0000-0000-0000-000000000001", "bbbbbbbb-0000-0000-0000-000000000002"


def chunk(n: int, text: str, ref: bool = False, paper: str = "p1") -> dict[str, object]:
    return {"id": f"c{n}", "paper_id": paper, "ordinal": n, "page_start": 3, "text": text,
            "is_reference": ref}  # fmt: skip


def test_only_unmarked_bibliography_passages_are_listed_in_reading_order() -> None:
    rows = newly_marked(
        [chunk(5, ENTRIES), chunk(2, "Short prose."), chunk(1, ENTRIES, True), chunk(3, ENTRIES)]
    )
    assert [r["id"] for r in rows] == ["c3", "c5"]


def test_ids_are_found_anywhere_in_a_published_answer() -> None:
    answer = {"sentences": [{"text": "x", "citations": [A, B]}], "other": {"deep": [A]}}
    assert ids_in(answer) == {A, B}
    assert ids_in({"text": "no ids"}) == set()


def test_the_search_is_the_live_one_narrowed_as_the_app_narrows() -> None:
    plain = search_sql("what's this", [0.5, 0.25], "col", [])
    assert "'what''s this'" in plain and "'[0.5,0.25]'::extensions.vector" in plain
    assert plain.endswith("10, 20, 60, null, null)")
    one = search_sql("q", [0.1], "col", [A])
    assert one.endswith(f"array['{A}']::uuid[], null)")
    two = search_sql("q", [0.1], "col", [A, B])
    assert two.endswith(f"array['{A}','{B}']::uuid[], 5)")


def test_questions_whose_top_ten_held_a_marked_passage_are_counted() -> None:
    tops = {"q1": ["c1", "c2"], "q2": ["c3"], "q3": []}
    assert count_hits(tops, {"c2", "c9"}) == ["q1"]
    assert count_hits(tops, set()) == []


def test_the_report_says_each_count_and_lists_each_passage() -> None:
    rows = [chunk(3, ENTRIES)]
    text = render({"p1": "A Paper"}, rows, {"c3": "Why?"}, {"c3"}, 79, {"q1": ["c3"]})
    assert "**1** in 1 papers" in text and "Cited by a published demo answer: **1**" in text
    assert "Holding a gold passage of the golden set: **1**" in text
    assert "**1 of 79**" in text
    assert "| A Paper | 3 | 3 | 69-72 (2016)." in text and "| yes | yes | 1 |" in text
    empty = render({}, [], {}, set(), 79, {})
    assert "**0**" in empty and "**0 of 79**" in empty

"""The parts of scripts/demo_cards_sheet.py that need no database, Docker or Groq."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import demo_cards_sheet as sheet  # noqa: E402


def test_night_is_eleven_pm_to_seven_am() -> None:
    assert [sheet.is_night(h) for h in (22, 23, 0, 6, 7, 12)] == [
        False,
        True,
        True,
        True,
        False,
        False,
    ]


def test_a_card_needs_room_under_the_cap() -> None:
    assert sheet.room_for_a_card(0, 100_000)
    assert sheet.room_for_a_card(92_000, 100_000)
    assert not sheet.room_for_a_card(92_001, 100_000)


def test_a_passage_is_labelled_by_section_and_pages() -> None:
    assert (
        sheet.passage_label({"section": "Results", "page_start": 4, "page_end": 4})
        == "Results p. 4"
    )
    assert sheet.passage_label({"page_start": 4, "page_end": 6}) == "pp. 4-6"
    assert sheet.passage_label({}) == "passage"


REPLY: dict[str, Any] = {
    "status": "made",
    "model": "m",
    "prompt_version": "card@1",
    "sources_sent": 7,
    "removed": 1,
    "usage": {"input_tokens": 100, "output_tokens": 20},
    "fields": {
        "question": [{"text": "It asks why.", "citations": ["c1", "gone"]}],
        "method": [],
    },
    "sources": [{"chunk_id": "c1", "text": "Line one.\nLine two.", "page_start": 2, "page_end": 2}],
}


def test_a_card_shows_each_sentence_with_the_full_passage_it_cites() -> None:
    text = sheet.render_card("Topic", {"title": "A paper"}, REPLY)
    assert "## Topic: A paper" in text
    assert "120 in all" in text and "1 sentences removed" in text
    assert "- It asks why.\n  - cites **p. 2**:\n    > Line one.\n    > Line two." in text
    assert "cites a passage not in the reply (gone)" in text
    assert text.count("_Not found in the passages LitLens read._") == 4  # all but the question


def test_the_sheet_has_a_preface_the_total_and_every_card() -> None:
    text = sheet.render_sheet(["## one", "## two"], 321, "2026-12-29 03:00")
    assert text.startswith("# Sample paper cards")
    assert "Tokens spent in all: 321." in text and "2026-12-29 03:00" in text
    assert text.index("## one") < text.index("## two")

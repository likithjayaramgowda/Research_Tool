"""The parts of scripts/demo_cards_sheet.py that need no database, Docker or Groq."""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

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


def test_a_passage_is_labelled_by_paper_section_and_pages() -> None:
    cited = {"section": "Results", "page_start": 4, "page_end": 4}
    assert sheet.passage_label(cited) == "Results p. 4"
    assert sheet.passage_label(cited, "A Paper") == "A Paper, Results p. 4"
    assert sheet.passage_label({"page_start": 4, "page_end": 6}) == "pp. 4-6"
    assert sheet.passage_label({}) == "passage"


def test_the_quotes_of_a_limitation_are_found_straight_or_curly() -> None:
    assert sheet.quotes_in('They say "a small sample" and \u201cno causal claim\u201d.') == [
        "a small sample",
        "no causal claim",
    ]
    assert sheet.quotes_in("No quotes here.") == []


REPLY: dict[str, Any] = {
    "status": "made",
    "model": "m",
    "prompt_version": "card@2",
    "sources_sent": 7,
    "removed": 1,
    "usage": {"input_tokens": 100, "output_tokens": 20},
    "fields": {
        "question": [{"text": "It asks why.", "citations": ["c1", "gone"]}],
        "method": [],
        "limitations": [
            {"text": 'Only "one small town" was studied.', "citations": ["c1"]},
        ],
    },
    "sources": [
        {
            "chunk_id": "c1",
            "text": "Line one.\nLine two.",
            "page_start": 2,
            "page_end": 2,
            "section": "Intro",
        }
    ],
}
PAPER = {"id": "p1", "title": "A paper"}


def test_empty_fields_are_named() -> None:
    assert sheet.empty_fields(REPLY) == ["method", "data", "findings"]


def test_a_card_shows_a_tick_box_each_sentence_and_the_full_passage_it_cites() -> None:
    text = sheet.render_card("Topic", PAPER, REPLY)
    assert "## Topic: A paper" in text
    assert "120 in all" in text and "1 sentences removed" in text
    assert "- [ ] **Question 1.** It asks why.\n" in text
    assert "  - cites **A paper, Intro p. 2**:\n    > Line one.\n    > Line two." in text
    assert "cites a passage not in the reply (gone)" in text
    assert text.count("**EMPTY:** _Not found in the passages LitLens read._") == 3


def test_a_limitation_shows_its_exact_quote_and_other_fields_do_not() -> None:
    text = sheet.render_card("Topic", PAPER, REPLY)
    assert '  - Quote to judge: "one small town"' in text
    assert "Quote to judge" not in text.split("### Method")[0]


def test_a_verdict_is_shown_under_its_sentence_else_it_says_not_yet_read() -> None:
    text = sheet.render_card("Topic", PAPER, REPLY, {"question.1": "**supported**: says why"})
    assert "  - Verdict: **supported**: says why" in text
    assert "  - Verdict: _not yet read_" in text  # the limitation has none


def test_a_field_a_check_took_out_is_marked_left_out_not_empty() -> None:
    reply = {**REPLY, "left_out": ["method"]}
    text = sheet.render_card("Topic", PAPER, reply)
    assert (
        text.count("**LEFT OUT:** _Left out: LitLens could not confirm it in the passages._") == 1
    )
    assert text.count("**EMPTY:** _Not found in the passages LitLens read._") == 2
    assert "method (left out), data, findings" in sheet.render_overview([("T", PAPER, reply)])


def test_notes_are_shown_under_their_sentence_before_the_verdict() -> None:
    text = sheet.render_card(
        "Topic", PAPER, REPLY, {"question.1": "ok"}, {"question.1": ["Check: would remove"]}
    )
    assert text.index("  - Check: would remove") < text.index("  - Verdict: ok")
    assert text.count("Check: would remove") == 1


def test_the_sheet_names_the_prompt_version_its_cards_were_made_with() -> None:
    three = {**REPLY, "prompt_version": "card@3"}
    assert sheet.draw([("T", PAPER, three)], {}, "now").startswith("# Paper cards (card@3)")


def test_the_overview_has_a_row_per_paper_with_its_empty_fields_and_tokens() -> None:
    table = sheet.render_overview([("Topic", PAPER, REPLY)])
    assert "| A paper | made | 7 | 1 | method, data, findings | 120 |" in table


def test_the_sheet_has_a_preface_the_total_the_overview_and_every_card() -> None:
    text = sheet.render_sheet(["## one", "## two"], 321, "2026-12-29 23:00", "| table |")
    assert text.startswith("# Paper cards (card@2)")
    assert "Tokens spent in all: 321." in text and "2026-12-29 23:00" in text
    assert text.index("| table |") < text.index("## one") < text.index("## two")


def test_drawing_again_from_saved_replies_adds_the_verdicts() -> None:
    text = sheet.draw([("Topic", PAPER, REPLY)], {"p1": {"question.1": "ok"}}, "now")
    assert "Tokens spent in all: 120." in text and "Verdict: ok" in text
    assert sheet.total_tokens([("T", PAPER, REPLY), ("T", PAPER, REPLY)]) == 240


def test_saved_replies_are_read_back(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    path.write_text('[["Topic", {"id": "p1"}, {"status": "made"}]]')
    assert sheet.load_replies(path) == [("Topic", {"id": "p1"}, {"status": "made"})]


def test_students_each_get_no_more_papers_than_a_days_allowance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    made: list[str] = []
    copied: list[list[str]] = []

    def new_student(_status: Mapping[str, str]) -> tuple[str, str]:
        made.append(f"token{len(made) + 1}")
        return made[-1], f"collection{len(made)}"

    def copy(
        _collection: str, batch: Sequence[tuple[str, dict[str, Any], list[dict[str, Any]]]]
    ) -> None:
        copied.append([str(p["id"]) for _t, p, _c in batch])

    monkeypatch.setattr(sheet, "new_student", new_student)
    monkeypatch.setattr(sheet, "copy_into_library", copy)
    found: list[tuple[str, dict[str, Any], list[dict[str, Any]]]] = [
        ("T", {"id": f"p{i}"}, []) for i in range(12)
    ]
    tokens = sheet.students_for({}, found)
    assert [len(c) for c in copied] == [6, 6]
    assert tokens["p0"] == tokens["p5"] == "token1" and tokens["p6"] == tokens["p11"] == "token2"


def refused(status: int, body: str = "") -> sheet.RefusedError:
    return sheet.RefusedError(status, body)


def scripted(monkeypatch: pytest.MonkeyPatch, *answers: object) -> list[object]:
    seen: list[object] = []
    queue = list(answers)

    def request(url: str, **_kw: object) -> object:
        seen.append(url)
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(sheet, "request", request)
    return seen


def test_a_busy_model_is_waited_out_and_asked_again(monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float] = []
    seen = scripted(
        monkeypatch,
        refused(429, '{"detail":{"code":"provider_busy"}}'),
        refused(429, '{"detail":{"code":"provider_busy"}}'),
        {"status": "made"},
    )
    assert sheet.ask_for_card("u", "t", waits.append) == {"status": "made"}
    assert waits == [sheet.BUSY_WAIT_SECONDS] * 2 and len(seen) == 3


def test_a_model_that_stays_busy_gives_a_failed_card_after_the_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    busy = refused(429, "provider_busy")
    seen = scripted(monkeypatch, *[busy] * (sheet.BUSY_RETRIES + 1))
    reply = sheet.ask_for_card("u", "t", lambda _s: None)
    assert reply["status"] == "failed" and "provider_busy" in reply["message"]
    assert len(seen) == sheet.BUSY_RETRIES + 1


@pytest.mark.parametrize(
    "error", [refused(429, "allowance_spent"), refused(502, "x"), TimeoutError("slow")]
)
def test_any_other_trouble_is_a_failed_card_at_once_and_not_retried(
    error: Exception, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = scripted(monkeypatch, error)
    waits: list[float] = []
    assert sheet.ask_for_card("u", "t", waits.append)["status"] == "failed"
    assert len(seen) == 1 and waits == []


def test_a_failed_card_is_drawn_as_failed_not_as_empty_fields() -> None:
    text = sheet.render_card("T", PAPER, sheet.failed("answered 502"))
    assert "**FAILED, no card was made:** answered 502" in text and "EMPTY" not in text
    assert "failed" in sheet.render_overview([("T", PAPER, sheet.failed("x"))])


def test_only_the_mostly_bibliography_passages_are_marked_in_the_local_copy() -> None:
    entries = (
        "69-72 (2016). J de Wit, et al., Atmospheric reconnaissance of the habitable-zone planets "
        "orbiting TRAPPIST-1. Nat. Astron. 1, 1-7 (2017). LJ Garcia, et al., HST/WFC3 "
        "transmission spectroscopy of the cold rocky planet. Astron. Astrophys. 665, A1 (2022). R "
        "Hu, F Gaillard, Narrow Loophole for atmospheres. ApJ 886, 142 (2019)."
    )
    prose = "We study how people work from home, and we find that they like it. " * 4
    chunks = [
        {"id": "a", "text": entries, "is_reference": False},
        {"id": "b", "text": prose, "is_reference": False},
    ]
    marked = sheet.with_bibliographies_marked(chunks)
    assert [c["is_reference"] for c in marked] == [True, False]
    assert chunks[0]["is_reference"] is False  # the input is not changed

"""The final reading sheet (round 3): which cards go in, how removed sentences leave a field, and
where a support-check line lands. Uses the real card@2 replies; no model is asked."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]

import card_support_eval as ev  # noqa: E402
import cards_final_sheet as final  # noqa: E402

ROUND2 = ev.load(ev.ROUND2)


def reply_with(**fields: list[str]) -> dict[str, Any]:
    return {
        "status": "made",
        "fields": {
            name: [{"id": f"{name}{i}", "text": t, "citations": []} for i, t in enumerate(ts, 1)]
            for name, ts in fields.items()
        },
        "sources": [],
        "left_out": [],
    }


def test_removing_a_sentence_renumbers_the_rest_and_remembers_where_each_was() -> None:
    mine, origin = final.without(reply_with(findings=["a", "b", "c"]), {"findings2"})
    assert [s["text"] for s in mine["fields"]["findings"]] == ["a", "c"]
    assert origin == {"findings.1": "findings.1", "findings.2": "findings.3"}
    assert mine["left_out"] == []


def test_a_field_the_removal_emptied_is_left_out_but_one_the_model_left_empty_is_not() -> None:
    mine, _ = final.without(reply_with(method=["x"], data=[]), {"method1"})
    assert mine["left_out"] == ["method"]


def test_verdicts_follow_their_sentence_to_its_new_place() -> None:
    origin = {"findings.1": "findings.1", "findings.2": "findings.3"}
    got = final.remap({"findings.1": "one", "findings.2": "gone", "findings.3": "three"}, origin)
    assert got == {"findings.1": "one", "findings.2": "three"}


def result(model: str, pid: str, *verdicts: tuple[str, bool, str]) -> dict[str, Any]:
    return {
        model: {
            pid: {
                "calls": [
                    {"verdicts": [{"id": i, "supported": ok, "reason": r} for i, ok, r in verdicts]}
                ]
            }
        }
    }


def test_a_support_note_names_the_model_and_the_reason_and_skips_supported_sentences() -> None:
    got = final.check_notes(
        "p1",
        result(
            "openai/gpt-oss-20b",
            "p1",
            ("findings2", False, "number is wrong"),
            ("data1", True, "ok"),
        ),
    )
    assert got == {"findings.2": ["Support check (gpt-oss-20b) would remove it: number is wrong"]}


def test_a_note_is_placed_at_the_sentences_new_place() -> None:
    notes = final.check_notes(
        "p1",
        result("qwen/qwen3.8-27b", "p1", ("findings3", False, "r")),
        {"findings.1": "findings.1", "findings.2": "findings.3"},
    )
    assert list(notes) == ["findings.2"]


def test_two_models_each_add_a_line() -> None:
    both = {
        **result("openai/gpt-oss-20b", "p1", ("data1", False, "a")),
        **result("qwen/qwen3.8-27b", "p1", ("data1", False, "b")),
    }
    assert len(final.check_notes("p1", both)["data.1"]) == 2


def ragas_section(text: str) -> str:
    return text.split("## RAG and LLM evaluation: Ragas")[1].split("\n## ")[0]


def test_the_sheet_has_the_four_kept_cards_without_the_owners_removals_and_the_drafts() -> None:
    drafts = [c for c in ROUND2 if final.starts(str(c[1]["title"]), final.REDRAFTED)]
    text = final.build(ROUND2, drafts, {}, {}, {}, {}, "now")
    for title in ("Making Retrieval", "Ragas:", "SelfCheckGPT", "Who Validates"):
        assert f": {title}" in text
    assert text.count("\n## ") == 10
    assert "A first look" not in text and "A new equilibrium" not in text
    # The owner removed Ragas Method 2 and Limitations 1, and Who Validates Data 2.
    assert "They also define prompts for assessing answer relevance" not in text
    assert "The authors note that" not in ragas_section(text)
    assert "Participants graded between five and ten LLM outputs" not in text
    ragas = ragas_section(text)
    assert "**LEFT OUT:**" in ragas.split("### Limitations")[1]


def test_the_sheet_says_what_the_reader_is_looking_at() -> None:
    text = final.head("now")
    assert "10 RAG papers" in text and "shown, not applied" in text
    assert "LEFT OUT" in text and "tables read cell by cell" in text

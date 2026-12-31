"""The 10 demo cards to publish (round 4): the owner's exact set of 51 sentences, the prompt
version stored with each card, the sheet that shows no verdict, and the one-statement write.
Uses the committed replies; nothing is asked of a model or of hosted."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent.parent)]

import demo_cards_publish as pub  # noqa: E402

CHOSEN = pub.load_set()
ROWS = [pub.row_of(c, "2026-12-31T10:00:00+01:00") for c in CHOSEN]


def short(card: pub.Chosen) -> str:
    return str(card.paper["title"])[:12]


def ids_of(card: pub.Chosen) -> list[str]:
    fields = card.reply["fields"]
    return [f"{name}{i}" for name in pub.FIELDS for i, _ in enumerate(fields.get(name) or [], 1)]


def test_the_set_is_ten_cards_and_exactly_51_sentences_in_the_sheets_order() -> None:
    assert len(CHOSEN) == 10 and sum(c.sentences() for c in CHOSEN) == 51
    assert [c.paper["title"].startswith(n) for c, n in zip(CHOSEN, pub.ORDER, strict=True)] == [
        True
    ] * 10


def test_each_paper_keeps_the_sentences_the_owner_chose() -> None:
    by = {n: c for c, n in zip(CHOSEN, pub.ORDER, strict=True)}
    assert len(ids_of(by["Making Retrieval"])) == 4
    assert len(ids_of(by["Ragas"])) == 5
    assert len(ids_of(by["SelfCheckGPT"])) == 9
    assert len(ids_of(by["Who Validates"])) == 7
    assert ids_of(by["ARES"]) == [
        "question1",
        "method1",
        "findings1",
        "limitations1",
        "limitations2",
    ]
    assert ids_of(by["Dense X"]) == ["question1", "method1", "method2", "data1", "findings1"]
    assert ids_of(by["RAGChecker"]) == [
        "question1",
        "method1",
        "data1",
        "findings1",
        "limitations1",
    ]
    assert ids_of(by["Self-RAG"]) == ["question1", "method1", "data1", "findings1"]
    assert ids_of(by["RAGBench"]) == ["question1", "data1", "findings1", "findings2"]
    assert ids_of(by["Seven Failure Points"]) == ["question1", "data1", "findings1"]


def test_the_removed_sentences_are_really_gone() -> None:
    by = {n: c for c, n in zip(CHOSEN, pub.ORDER, strict=True)}
    text = {n: json.dumps(c.reply["fields"]) for n, c in by.items()}
    assert "ARES ranked RAG systems more accurately than RAGAS and GPT" not in text["ARES"]
    assert "256,885,003 propositions" in text["Dense X"]  # Data 1 stays
    assert "NQ, TQA, WebQ, SQuAD, Entity Questions" not in text["Dense X"]  # Data 2 goes
    assert "significantly outperforms passage" not in text["Dense X"]  # Findings 1 goes
    assert "+4.1" in text["Dense X"]  # the old Findings 2 stays, as Findings 1
    assert "Human evaluators report higher plausibility" not in text["Self-RAG"]


def test_the_prompt_version_stored_is_the_one_that_wrote_each_card() -> None:
    versions = {n: c.prompt_version for c, n in zip(CHOSEN, pub.ORDER, strict=True)}
    assert versions == {
        "Making Retrieval": "card@2",
        "Ragas": "card@2",
        "SelfCheckGPT": "card@2",
        "Who Validates": "card@2",
        "ARES": "card@3",
        "Dense X": "card@3",
        "RAGBench": "card@2",
        "RAGChecker": "card@3",
        "Self-RAG": "card@3",
        "Seven Failure Points": "card@2",
    }
    assert {r["prompt_version"] for r in ROWS} == {"card@2", "card@3"}


def test_a_set_of_the_wrong_size_stops() -> None:
    from card_support_eval import ROUND2, load

    drafts = load(pub.ROUND3)
    with pytest.raises(ValueError, match="STOP: expected 10 cards and 51 sentences, got 6 and 32"):
        pub.demo_set(load(ROUND2), [])
    one_more: dict[str, frozenset[str]] = {**pub.CARD3, "ARES": frozenset()}
    try:
        pub.CARD3 = one_more  # type: ignore[misc]
        with pytest.raises(ValueError, match="got 10 and 52"):
            pub.demo_set(load(ROUND2), drafts)
    finally:
        pub.CARD3 = {  # type: ignore[misc]
            "ARES": frozenset({"findings1"}),
            "Dense X": frozenset({"data2", "findings1"}),
            "RAGChecker": frozenset(),
            "Self-RAG": frozenset({"findings2"}),
        }


def test_the_sheet_has_51_tick_boxes_and_no_verdict_or_model_flag() -> None:
    sheet = pub.render_sheet(CHOSEN, "2026-12-31 10:00")
    assert len(re.findall(r"^- \[ \] \*\*", sheet, re.MULTILINE)) == 51
    for word in ("Verdict", "Support check", "would remove", "not yet read", "gpt-oss-20b", "qwen"):
        assert word not in sheet
    assert "cards read and approved" in sheet


def test_every_sentence_in_the_sheet_shows_its_passages_in_full() -> None:
    sheet = pub.render_sheet(CHOSEN, "x")
    for card in CHOSEN:
        sources = {s["chunk_id"]: s["text"] for s in card.reply["sources"]}
        for field in card.reply["fields"].values():
            for sentence in field:
                for chunk in sentence["citations"]:
                    assert sources[chunk].strip().splitlines()[0] in sheet


def test_a_citation_that_was_not_saved_stops_the_sheet() -> None:
    card = CHOSEN[0]
    broken = pub.Chosen(card.topic, card.paper, {**card.reply, "sources": []})
    with pytest.raises(ValueError, match="STOP"):
        pub.render_card(broken)


def test_a_field_taken_out_says_left_out_and_one_never_written_says_not_found() -> None:
    ragbench = next(c for c in CHOSEN if str(c.paper["title"]).startswith("RAGBench"))
    sheet = pub.render_card(ragbench)
    assert (
        "Left out: LitLens could not confirm it in the passages." in sheet
    )  # method: owner removed
    assert "Not found in the passages LitLens read." in sheet  # data/limitations never written


def test_a_row_has_the_columns_the_citations_and_who_checked_it() -> None:
    row = ROWS[4]  # ARES
    assert row["checked"] == "person" and row["model"] == "openai/gpt-oss-120b"
    assert row["question"].startswith("The paper aims to evaluate")
    assert row["data"] is None and row["left_out"] == ["data"]
    first = row["citations"]["findings"][0]
    assert set(first) == {"text", "chunks"} and first["chunks"]
    assert row["findings"] == first["text"]  # one sentence left in findings
    assert '"note":' not in json.dumps(row)  # no warnings on a demo card


def test_the_rows_pass_their_own_check_and_a_bad_one_does_not() -> None:
    assert pub.check_rows(ROWS) == []
    assert any("9 cards" in p for p in pub.check_rows(ROWS[:9]))
    assert any("distinct" in p for p in pub.check_rows([*ROWS[:9], ROWS[0]]))
    bad: dict[str, Any] = {**ROWS[0], "checked": "model"}
    assert any("person-checked" in p for p in pub.check_rows([bad, *ROWS[1:]]))
    empty: dict[str, Any] = {**ROWS[0], **{n: None for n in pub.FIELDS}}
    assert any("no text" in p for p in pub.check_rows([empty, *ROWS[1:]]))
    odd: dict[str, Any] = {**ROWS[0], "citations": {"data": [{"text": "t", "chunks": ["nope"]}]}}
    assert any("not a uuid" in p for p in pub.check_rows([odd, *ROWS[1:]]))


def test_the_cited_passages_are_listed_once_each() -> None:
    chunks = pub.chunk_ids(ROWS)
    assert len(chunks) == len(set(chunks)) > 10


def test_publishing_is_one_statement_that_fails_unless_exactly_ten_cards_are_written() -> None:
    sql = pub.publish_sql(ROWS)
    assert sql.startswith("do $$") and sql.endswith("end $$;") and sql.count(";") > 0
    assert "on conflict (paper_id) do update" in sql
    assert "if n <> 10 then" in sql and "raise exception" in sql
    assert "checked" in sql and "'person'" not in sql  # the value comes from the payload
    with pytest.raises(ValueError, match="9 cards"):
        pub.publish_sql(ROWS[:9])


def test_a_payload_that_could_end_its_own_quoting_is_refused() -> None:
    evil: dict[str, Any] = {**ROWS[0], "question": "x $cards_payload$ y"}
    with pytest.raises(ValueError, match="quoting tag"):
        pub.publish_sql([evil, *ROWS[1:]])


def test_undo_deletes_exactly_the_ten_person_checked_cards_or_nothing() -> None:
    ids = [str(r["paper_id"]) for r in ROWS]
    sql = pub.undo_sql(ids)
    assert "checked = 'person'" in sql and "if n <> 10 then" in sql
    assert all(i in sql for i in ids)
    for bad in (ids[:9], [*ids[:9], ids[0]], [*ids[:9], "x'; drop table papers; --"]):
        with pytest.raises(ValueError):
            pub.undo_sql(bad)


def hosted(have: set[str], papers: int, chunks: int) -> Callable[[str], list[dict[str, Any]]]:
    def ask(sql: str) -> list[dict[str, Any]]:
        if "information_schema.columns" in sql:
            return [{"column_name": c} for c in sorted(have)]
        if "from public.papers" in sql:
            return [{"n": papers}]
        return [{"n": chunks}]

    return ask


def test_the_hosted_check_wants_the_migration_the_papers_and_every_passage() -> None:
    n = len(pub.chunk_ids(ROWS))
    assert pub.check_hosted(ROWS, hosted({"left_out", "checked"}, 10, n)) == []
    missing = pub.check_hosted(ROWS, hosted({"left_out"}, 10, n))
    assert missing == ["hosted has no paper_cards.checked: apply the migration first (D32)"]
    assert any(
        "10 papers" in p for p in pub.check_hosted(ROWS, hosted({"left_out", "checked"}, 9, n))
    )
    assert any(
        "passages" in p for p in pub.check_hosted(ROWS, hosted({"left_out", "checked"}, 10, n - 1))
    )


def test_verify_compares_the_text_prompt_checked_and_citations_with_what_was_saved() -> None:
    def there(rows: list[dict[str, Any]]) -> Callable[[str], list[dict[str, Any]]]:
        def ask(_sql: str) -> list[dict[str, Any]]:
            return rows

        return ask

    on_hosted = [
        {
            **{k: r[k] for k in (*pub.FIELDS, "prompt_version", "checked", "paper_id")},
            "citations": json.dumps(r["citations"]),
        }
        for r in ROWS
    ]
    assert pub.verify_hosted(ROWS, there(on_hosted)) == []
    changed = [{**on_hosted[0], "findings": "edited"}, *on_hosted[1:]]
    assert any("findings differs" in p for p in pub.verify_hosted(ROWS, there(changed)))
    assert any("no card on hosted" in p for p in pub.verify_hosted(ROWS, there(on_hosted[1:])))
    other = [{**on_hosted[0], "citations": "{}"}, *on_hosted[1:]]
    assert any("citations differ" in p for p in pub.verify_hosted(ROWS, there(other)))


def test_the_sheet_command_writes_the_file_and_apply_needs_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(pub, "OUT", tmp_path / "sheet.md")
    assert pub.main(["sheet"]) == 0
    assert (tmp_path / "sheet.md").read_text().count("- [ ] **") == 51
    asked: list[str] = []

    def fake_hosted(sql: str, *, write: bool) -> list[dict[str, Any]]:
        asked.append(sql)
        return []

    monkeypatch.setattr(pub, "hosted_query", fake_hosted)
    assert pub.main(["apply"]) == 1 and asked == []  # no --approved: nothing is even read
    assert "STOP" in capsys.readouterr().out
    assert pub.main(["undo"]) == 1 and asked == []

"""Slice 2.7 in the API: one question at a time, the two site-wide refusals, and the daily cron.

The caps themselves live in the database (supabase/tests/database/guardrails.test.sql); here the
API must say the right thing, charge nothing it should not, and always give the slot back.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import pytest
from fake_supabase import USER, FakeSupabase
from fastapi.testclient import TestClient
from test_questions import AUTH, GOOD, MODEL, Rig, code, final, usage_calls

from app import embedding, keep_alive, questions, wake
from app.main import app
from app.session import Caller
from app.supabase import Reply, UserSupabase
from litlens_core.llm import ProviderUnavailableError

client = TestClient(app)
SLOT = "/rest/v1/rpc/begin_question"
FREE = "/rest/v1/rpc/end_question"


@pytest.fixture
def rig(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Rig:
    return Rig(supabase, monkeypatch)


def freed(supabase: FakeSupabase) -> list[Any]:
    return [c.body for c in supabase.made("POST", FREE)]


# ── one question in flight ──────────────────────────────────────────────────────────────────
def test_a_second_question_is_refused_and_charged_nothing(rig: Rig) -> None:
    rig.supabase.slot = Reply(200, None)  # the first one is still running
    response = rig.ask()
    assert (response.status_code, code(response)) == (429, "question_in_flight")
    assert usage_calls(rig.supabase) == []
    assert rig.embedder.texts == [] and rig.provider.seen == []
    assert freed(rig.supabase) == []  # the running question's slot is not touched


def test_the_slot_is_taken_before_the_charge(rig: Rig) -> None:
    rig.ask()
    log = rig.supabase.log
    assert log.index(f"POST {SLOT}") < log.index("POST /rest/v1/rpc/record_usage question")


def test_an_answered_question_frees_its_slot_once_before_saving(rig: Rig) -> None:
    final(rig.ask())
    assert freed(rig.supabase) == [{"held": "slot-token"}]
    log = rig.supabase.log
    assert log.index(f"POST {FREE}") < log.index("POST /rest/v1/messages")


def test_no_evidence_frees_the_slot(rig: Rig) -> None:
    rig.supabase.search = Reply(200, [])
    assert final(rig.ask())["status"] == "no_evidence"
    assert len(freed(rig.supabase)) == 1


def test_a_spent_allowance_frees_the_slot(rig: Rig) -> None:
    rig.supabase.question_charge = Reply(429, {"code": "allowance_spent"})
    assert code(rig.ask()) == "allowance_spent"
    assert len(freed(rig.supabase)) == 1


def test_a_failed_embedding_frees_the_slot(rig: Rig) -> None:
    rig.embedder.error = embedding.EmbedError("unavailable")
    assert code(rig.ask()) == "search_unavailable"
    assert len(freed(rig.supabase)) == 1


def test_a_failed_database_read_frees_the_slot(rig: Rig) -> None:
    rig.supabase.unreachable = {"/rest/v1/chunks"}
    assert code(rig.ask()) == "supabase_unavailable"
    assert len(freed(rig.supabase)) == 1


def test_a_model_that_refuses_before_the_first_word_frees_the_slot(rig: Rig) -> None:
    rig.provider.script[MODEL] = [ProviderUnavailableError("down")] * 3
    assert rig.ask().status_code == 503
    assert len(freed(rig.supabase)) == 1


def test_a_reader_who_hangs_up_frees_the_slot(rig: Rig) -> None:
    db = UserSupabase("https://example.supabase.co", "k", "a.b.c", rig.supabase.send)
    caller = Caller(user_id=USER, is_anonymous=False, token="a.b.c", db=db)
    events = questions.ask(
        caller, questions.QuestionRequest(question="Does sleep matter?"), rig.services()
    )
    assert next(events)["type"] == "start"
    assert freed(rig.supabase) == []  # still running: the slot is still held
    events.close()  # type: ignore[attr-defined]
    assert len(freed(rig.supabase)) == 1


def test_a_slot_that_cannot_be_freed_does_not_spoil_the_answer(
    rig: Rig, caplog: pytest.LogCaptureFixture
) -> None:
    rig.supabase.unreachable = {FREE}
    rig.provider.script[MODEL] = [GOOD]
    with caplog.at_level(logging.WARNING):
        assert final(rig.ask())["status"] == "answered"
    assert "slot was not freed" in caplog.text


def test_if_the_slot_cannot_be_taken_nothing_is_charged(rig: Rig) -> None:
    rig.supabase.slot = Reply(500, {})
    assert code(rig.ask()) == "supabase_unavailable"
    assert usage_calls(rig.supabase) == []


def test_a_prepared_demo_answer_needs_no_slot(rig: Rig) -> None:
    rig.supabase.slot = Reply(200, None)
    rig.supabase.demo_answers = [
        {
            "question": "What is RAG?",
            "answer": [{"id": "s1", "text": "It retrieves.", "citations": []}],
            "model": MODEL,
            "prompt_version": "answer@4",
        }
    ]
    assert final(rig.ask("What is RAG?", scope="demo"))["precomputed"] is True
    assert rig.supabase.made("POST", SLOT) == []


def test_a_bad_question_never_takes_the_slot(rig: Rig) -> None:
    assert code(rig.ask("   ")) == "question_empty"
    assert rig.supabase.made("POST", SLOT) == []


# ── the site-wide caps at the upload intent ─────────────────────────────────────────────────
FILE = {"file_name": "A study.pdf", "size": 1234, "content_type": "application/pdf"}


@pytest.mark.parametrize("reason", ["processing_full", "libraries_full", "student_limit_reached"])
def test_a_full_site_refuses_the_upload_before_anything_is_stored(
    supabase: FakeSupabase, reason: str
) -> None:
    supabase.insert = Reply(409, {"code": "PT409", "message": reason})
    response = client.post("/api/v1/uploads/intent", json=FILE, headers=AUTH)
    assert (response.status_code, code(response)) == (409, reason)
    assert supabase.made("POST", "/storage/v1/object/upload/sign/") == []


def test_the_refusals_say_nothing_about_how_many_are_left(supabase: FakeSupabase) -> None:
    for reason in ("processing_full", "libraries_full"):
        supabase.insert = Reply(409, {"message": reason})
        detail = client.post("/api/v1/uploads/intent", json=FILE, headers=AUTH).json()["detail"]
        assert not any(character.isdigit() for character in detail["message"])


def test_the_students_own_limit_is_stated_in_the_refusal(supabase: FakeSupabase) -> None:
    supabase.insert = Reply(409, {"message": "student_limit_reached"})
    detail = client.post("/api/v1/uploads/intent", json=FILE, headers=AUTH).json()["detail"]
    assert "40 processed papers" in detail["message"]
    assert "next month" in detail["message"]


@pytest.mark.parametrize("reason", ["processing_full", "student_limit_reached"])
def test_a_month_that_filled_during_the_upload_removes_the_paper_and_file(
    supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch, reason: str
) -> None:
    paper = "33333333-3333-3333-3333-333333333333"
    path = f"{USER}/{paper}.pdf"
    supabase.papers = [
        {"id": paper, "storage_path": path, "status": "uploading", "file_size_bytes": 10}
    ]
    supabase.patched = Reply(409, {"code": "PT409", "message": reason})
    pokes: list[object] = []
    monkeypatch.setattr(wake, "poke", pokes.append)
    response = client.post(f"/api/v1/uploads/{paper}/complete", headers=AUTH)
    assert (response.status_code, code(response)) == (409, reason)
    (deleted,) = supabase.made("DELETE", "/rest/v1/papers")
    assert deleted.query == {"id": f"eq.{paper}"}
    (removed,) = supabase.made("DELETE", "/storage/v1/object/papers")
    assert removed.body == {"prefixes": [path]}
    assert pokes == []


# ── the daily cron starts the clean-up ──────────────────────────────────────────────────────
SETTINGS = {
    wake.URL_ENV: "https://worker.example.test/wake",
    wake.KEY_ENV: "wk-key",
    wake.SECRET_ENV: "wk-secret",
}
CRON = "/api/v1/cron/keep-alive"


def test_the_cleanup_poke_is_the_wake_call_marked_daily() -> None:
    sent: list[wake.WakeTarget] = []

    def send(target: wake.WakeTarget) -> int:
        sent.append(target)
        return 200

    assert wake.start_cleanup(SETTINGS, send) == "woken"
    assert [(t.host, t.path, t.key) for t in sent] == [
        ("worker.example.test", "/wake?daily=true", "wk-key")
    ]


def test_an_upload_poke_is_not_marked_daily() -> None:
    sent: list[str] = []
    wake.poke(SETTINGS, lambda t: sent.append(t.path) or 200)
    assert sent == ["/wake"]


@pytest.fixture
def cron(monkeypatch: pytest.MonkeyPatch) -> list[Mapping[str, str]]:
    """A cron that can reach its database; returns the clean-ups it asked for."""
    monkeypatch.setenv("CRON_SECRET", "s3cret-cron")
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", "anon")

    def reachable(_: object) -> int:
        return 200

    monkeypatch.setattr(keep_alive, "ping_database", reachable)
    asked: list[Mapping[str, str]] = []

    def start(environ: Mapping[str, str]) -> wake.Poked:
        asked.append(environ)
        return "woken"

    monkeypatch.setattr(wake, "start_cleanup", start)
    return asked


def test_the_daily_cron_starts_the_cleanup(cron: list[Mapping[str, str]]) -> None:
    response = client.get(CRON, headers={"Authorization": "Bearer s3cret-cron"})
    assert response.json() == {"status": "ok", "cleanup": "started"}
    assert len(cron) == 1


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_nobody_else_can_start_it(cron: list[Mapping[str, str]], headers: dict[str, str]) -> None:
    assert client.get(CRON, headers=headers).status_code == 401
    assert cron == []


@pytest.mark.parametrize("poked", ["failed", "paused"])
def test_a_cleanup_that_did_not_start_leaves_the_keep_alive_ok(
    cron: list[Mapping[str, str]], monkeypatch: pytest.MonkeyPatch, poked: str
) -> None:

    def start(_: object) -> str:
        return poked

    monkeypatch.setattr(wake, "start_cleanup", start)
    response = client.get(CRON, headers={"Authorization": "Bearer s3cret-cron"})
    assert (response.status_code, response.json()["cleanup"]) == (200, "not started")

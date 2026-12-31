"""The API's model client: Groq only, no raw provider errors."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from fastapi import HTTPException

from app import llm
from litlens_core.llm import (
    GROQ_MODELS,
    AllUnavailableError,
    Delta,
    GroqProvider,
    InvalidOutputError,
    Message,
    ProviderExhaustedError,
    ProviderRejectedError,
    Request,
)
from litlens_core.llm.local import gemini_for_local_iteration


def detail(error: HTTPException) -> dict[str, str]:
    return error.detail  # type: ignore[return-value]


def test_no_key_means_no_client() -> None:
    assert llm.build_client({}) is None
    assert llm.build_client({"GROQ_API_KEY": ""}) is None


def test_with_a_key_the_client_uses_groq_models_in_order() -> None:
    client = llm.build_client({"GROQ_API_KEY": "gsk_x"})
    assert client is not None
    assert tuple(client.models) == GROQ_MODELS
    assert isinstance(client.provider, GroqProvider)


def test_get_client_without_a_key_is_the_not_configured_refusal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "_client", None)
    with pytest.raises(HTTPException) as caught:
        llm.get_client({})
    assert detail(caught.value)["code"] == "not_configured"


def test_get_client_builds_once_per_process(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "_client", None)
    first = llm.get_client({"GROQ_API_KEY": "gsk_x"})
    assert llm.get_client({}) is first  # later calls need no environment


def test_every_model_out_of_quota_is_the_honest_429_with_its_own_code() -> None:
    refusal = llm.refusal_for(ProviderExhaustedError(7200, daily=True))
    assert refusal.status_code == 429
    assert detail(refusal)["code"] == "provider_exhausted"


def test_a_per_minute_limit_is_busy_not_used_up() -> None:
    refusal = llm.refusal_for(ProviderExhaustedError(45))
    assert refusal.status_code == 429
    assert detail(refusal)["code"] == "provider_busy"


@pytest.mark.parametrize(
    "error",
    [
        AllUnavailableError("x"),
        ProviderRejectedError(401, "invalid_api_key"),
        InvalidOutputError("x"),
    ],
)
def test_other_failures_are_a_plain_503_that_shows_nothing_of_the_provider(
    error: Exception,
) -> None:
    refusal = llm.refusal_for(error)  # type: ignore[arg-type]
    assert refusal.status_code == 503
    assert detail(refusal)["code"] == "provider_unavailable"
    assert "401" not in str(refusal.detail) and "invalid_api_key" not in str(refusal.detail)


def test_gemini_is_refused_unless_the_local_switch_is_set() -> None:
    with pytest.raises(PermissionError):
        gemini_for_local_iteration({"GEMINI_API_KEY": "k"})
    with pytest.raises(PermissionError):
        gemini_for_local_iteration({"LITLENS_LOCAL_LLM": "0", "GEMINI_API_KEY": "k"})
    assert gemini_for_local_iteration({"LITLENS_LOCAL_LLM": "1", "GEMINI_API_KEY": "k"})


def _imported(tree: ast.AST) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
            found.update(f"{node.module}.{a.name}" for a in node.names)
    return found


def test_the_api_never_imports_the_gemini_module() -> None:
    sources = list(Path(__file__).parents[1].joinpath("app").rglob("*.py"))
    assert sources
    for path in sources:
        imported = _imported(ast.parse(path.read_text()))
        assert "litlens_core.llm.local" not in imported, path


def test_the_import_check_would_catch_each_way_of_importing_it() -> None:
    for code in (
        "import litlens_core.llm.local",
        "from litlens_core.llm import local",
        "from litlens_core.llm.local import gemini_for_local_iteration",
    ):
        assert "litlens_core.llm.local" in _imported(ast.parse(code))


# ── the scripted model for browser tests (ADR 0021) ─────────────────────────────────────────────
LOCAL = {"LITLENS_FAKE_LLM": "1", "NEXT_PUBLIC_SUPABASE_URL": "http://127.0.0.1:54321"}


def test_the_scripted_model_needs_the_switch_and_a_local_database() -> None:
    assert llm.fake_allowed(LOCAL)
    assert llm.fake_allowed({**LOCAL, "NEXT_PUBLIC_SUPABASE_URL": "http://localhost:54321"})
    assert not llm.fake_allowed({})
    assert not llm.fake_allowed({**LOCAL, "LITLENS_FAKE_LLM": "true"})
    assert not llm.fake_allowed({"NEXT_PUBLIC_SUPABASE_URL": "http://127.0.0.1:54321"})


def test_a_deployed_database_never_gets_the_scripted_model() -> None:
    hosted = {"LITLENS_FAKE_LLM": "1", "NEXT_PUBLIC_SUPABASE_URL": "https://abc.supabase.co"}
    assert not llm.fake_allowed(hosted)
    assert llm.build_client(hosted) is None
    for sneaky in ("https://127.0.0.1.evil.example", "https://localhost.evil.example"):
        assert not llm.fake_allowed({**hosted, "NEXT_PUBLIC_SUPABASE_URL": sneaky})


def test_the_scripted_model_quotes_the_first_source_and_nothing_else() -> None:
    client = llm.build_client(LOCAL)
    assert client is not None
    source = "[1] A Paper (p. 2)\nLight reduced drift by half in every trial. More text follows."
    request = Request(
        model="echo", messages=(Message("user", source + "\n\n[2] B (p. 1)\nOther."),)
    )
    text = llm.EchoProvider()._answer(request)  # pyright: ignore[reportPrivateUsage]
    expected = "Light reduced drift by half in every trial [1]. "
    assert text == expected + 'The passage begins "Light reduced drift by" [1].'
    streamed = "".join(e.text for e in llm.EchoProvider().stream(request) if isinstance(e, Delta))
    assert streamed.split() == text.split()


def test_the_busy_wait_is_a_setting_with_a_default_of_twenty_seconds() -> None:
    assert llm.busy_wait_s({}) == 20.0
    assert llm.busy_wait_s({"LITLENS_BUSY_WAIT_S": "2.5"}) == 2.5
    client = llm.build_client({"GROQ_API_KEY": "gsk_x", "LITLENS_BUSY_WAIT_S": "0"})
    assert client is not None and client.max_wait_s == 0


@pytest.mark.parametrize("value", ["soon", "-1", "nan", "inf"])
def test_an_unusable_busy_wait_raises(value: str) -> None:
    with pytest.raises(ValueError):
        llm.busy_wait_s({"LITLENS_BUSY_WAIT_S": value})


def test_the_scripted_model_has_a_lenticular_reply_for_the_browser_test() -> None:
    user = "[1] A Paper (p. 2)\nLight reduced drift by half. More.\n\nQuestion: lenticular?"
    text = llm.EchoProvider()._answer(Request("echo", (Message("user", user),)))  # pyright: ignore[reportPrivateUsage]
    assert "【1】" in text and "【1†L1-L4】" in text and "\nNOT COVERED: " in text
    # The word in a SOURCE changes nothing: only the question does.
    other = "[1] lenticular (p. 2)\nlenticular lenses bend light here.\n\nQuestion: why?"
    assert "【" not in llm.EchoProvider()._answer(Request("echo", (Message("user", other),)))  # pyright: ignore[reportPrivateUsage]


# ── the scripted model's paper card (slice 3.1) ─────────────────────────────────────────────
def _card_request(user: str, schema: dict[str, object] | None = None) -> Request:
    return Request("echo", (Message("user", user),), json_schema=schema, schema_name="CardFields")


def test_the_scripted_model_writes_a_checkable_card_from_the_first_passage() -> None:
    user = (
        "Paper: P\n\nPassages:\n\n[1] P (p. 1)\nIt ran 3 tests. More text here.\n\n"
        "[2] P (p. 2)\nOther."
    )
    card = json.loads(llm.EchoProvider().complete(_card_request(user, {"type": "object"})).text)
    assert card["question"] == [{"text": "It ran 3 tests.", "sources": [1]}]
    assert card["findings"] == card["question"]
    assert [card[k] for k in ("method", "data", "limitations")] == [None, None, None]


def test_the_scripted_model_says_nothing_when_there_is_no_passage() -> None:
    card = json.loads(llm.EchoProvider().complete(_card_request("none", {"type": "object"})).text)
    assert card["question"] is None and card["findings"] is None


def test_only_the_card_schema_gets_a_card() -> None:
    text = llm.EchoProvider().complete(_card_request("[1] x\nOne.", None)).text
    assert not text.startswith("{")


# ── the checking model (cards, round 4) ─────────────────────────────────────────────────────
def test_no_key_means_no_checker_and_a_deployed_database_never_gets_the_scripted_one() -> None:
    assert llm.build_checker({}) is None
    hosted = {"LITLENS_FAKE_LLM": "1", "NEXT_PUBLIC_SUPABASE_URL": "https://abc.supabase.co"}
    assert llm.build_checker(hosted) is None


def test_the_checker_is_qwen_alone_and_never_waits_long_for_it() -> None:
    client = llm.build_checker({"GROQ_API_KEY": "gsk_x"})
    assert client is not None
    assert tuple(client.models) == ("qwen/qwen3.8-27b",) == (llm.CHECK_MODEL,)
    assert client.max_wait_s == llm.CHECK_WAIT_S == 10.0
    assert isinstance(client.provider, GroqProvider)
    assert llm.CHECK_MODEL not in GROQ_MODELS[:1]  # a different model from the first writer


def test_get_checker_without_a_key_is_the_not_configured_refusal_and_builds_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(llm, "_checker", None)
    with pytest.raises(HTTPException) as caught:
        llm.get_checker({})
    assert detail(caught.value)["code"] == "not_configured"
    first = llm.get_checker({"GROQ_API_KEY": "gsk_x"})
    assert llm.get_checker({}) is first


def test_the_scripted_second_reader_doubts_only_a_sentence_that_says_flagme() -> None:
    text = (
        "Sentence question1: Fine.\nPassages it cites:\n[1] x\n\nSentence method2: FLAGME this.\n"
    )
    request = Request(
        model="echo",
        messages=(Message("user", text),),
        json_schema={"type": "object"},
        schema_name="SupportReply",
    )
    done = llm.EchoProvider().complete(request)
    verdicts = {v["id"]: v["supported"] for v in json.loads(done.text)["verdicts"]}
    assert verdicts == {"question1": True, "method2": False}

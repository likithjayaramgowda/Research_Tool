"""Token accounting from the API side: what is sent to record_usage, and that it never raises."""

from __future__ import annotations

import logging

import pytest
from fake_supabase import ANON_KEY, URL, FakeSupabase

from app.supabase import Reply, UserSupabase
from app.usage import MAX_PER_CALL, record_tokens
from litlens_core.llm import Usage


def user(fake: FakeSupabase) -> UserSupabase:
    return UserSupabase(URL, ANON_KEY, "token", fake.send)


def sent(fake: FakeSupabase) -> list[tuple[str, int]]:
    return [
        (c.body["kind"], c.body["amount"]) for c in fake.made("POST", "/rest/v1/rpc/record_usage")
    ]


def test_both_counts_are_recorded_with_the_users_own_token() -> None:
    fake = FakeSupabase()
    assert record_tokens(user(fake), Usage(1200, 85)) is True
    assert sent(fake) == [("input_tokens", 1200), ("output_tokens", 85)]
    assert fake.calls[0].headers["Authorization"] == "Bearer token"


def test_nothing_in_the_request_names_whose_tokens_they_are() -> None:
    fake = FakeSupabase()
    record_tokens(user(fake), Usage(5, 5))
    assert all(set(c.body) == {"kind", "amount"} for c in fake.calls)


def test_zero_counts_are_not_sent() -> None:
    fake = FakeSupabase()
    assert record_tokens(user(fake), Usage(0, 0)) is True
    assert fake.calls == []


def test_a_count_over_the_per_call_cap_is_written_in_pieces_not_lost() -> None:
    fake = FakeSupabase()
    record_tokens(user(fake), Usage(MAX_PER_CALL * 2 + 7, 0))
    assert sent(fake) == [("input_tokens", MAX_PER_CALL)] * 2 + [("input_tokens", 7)]


def test_a_refusal_is_reported_and_logged_never_raised(caplog: pytest.LogCaptureFixture) -> None:
    fake = FakeSupabase(usage=Reply(400, {"message": "secret-detail"}))
    with caplog.at_level(logging.WARNING, logger="litlens.usage"):
        assert record_tokens(user(fake), Usage(10, 10)) is False
    assert "answered 400" in caplog.text
    assert "secret-detail" not in caplog.text


def test_an_unreachable_database_is_reported_never_raised() -> None:
    fake = FakeSupabase(unreachable={"/rest/v1/rpc/record_usage"})
    assert record_tokens(user(fake), Usage(10, 10)) is False

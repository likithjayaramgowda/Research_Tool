"""Shared fixtures: the API with a pretend Supabase behind it."""

import pytest
from fake_supabase import ANON_KEY, URL, FakeSupabase

from app import session, tokens


@pytest.fixture
def supabase(monkeypatch: pytest.MonkeyPatch) -> FakeSupabase:
    fake = FakeSupabase()
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", URL)
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", ANON_KEY)

    def connect(_target: object) -> FakeSupabase:
        return fake

    monkeypatch.setattr(session, "connect", connect)

    # These tests drive the identity logic through the fake Auth answer, i.e. the path a token
    # signed with the old shared secret takes. The local check itself is in test_tokens.py.
    class Legacy:
        def verify(self, token: str) -> tokens.Verified:
            raise tokens.LegacyTokenError

    def legacy_only(_url: str) -> Legacy:
        return Legacy()

    monkeypatch.setattr(tokens, "verifier_for", legacy_only)
    return fake

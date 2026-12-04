"""Shared fixtures: the API with a pretend Supabase behind it."""

import pytest
from fake_supabase import ANON_KEY, URL, FakeSupabase

from app import session


@pytest.fixture
def supabase(monkeypatch: pytest.MonkeyPatch) -> FakeSupabase:
    fake = FakeSupabase()
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", URL)
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", ANON_KEY)

    def connect(_target: object) -> FakeSupabase:
        return fake

    monkeypatch.setattr(session, "connect", connect)
    return fake

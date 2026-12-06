"""Local token verification against REAL Supabase Auth tokens (open item 15).

api/tests/test_tokens.py proves the checks with keys it makes itself. These prove the parts only
the real Auth can: that the claims, issuer and audience of the tokens it really issues are what
the verifier expects, for signed-in and anonymous sessions alike.

Local Supabase signs with the old shared secret (HS256) unless `signing_keys_path` is set in
supabase/config.toml, as CI and the setup notes do. Both situations are tested: with signing
keys the token is checked locally; without them it is handed to Auth (the legacy path).
"""

from __future__ import annotations

from collections.abc import Callable

import jwt
import pytest
from supa import Session, Settings

from app import tokens
from app.tokens import LegacyTokenError, TokenRefusedError


def verifier(settings: Settings) -> tokens.Verifier:
    return tokens.Verifier(f"{settings.url}/auth/v1", tokens.fetch_jwks(settings.url))


def token_of(session: Session) -> str:
    assert session.access_token
    return session.access_token


def algorithm(session: Session) -> str:
    return str(jwt.get_unverified_header(token_of(session))["alg"])


def test_a_real_signed_in_token_is_verified_locally(
    settings: Settings, make_user: Callable[[], Session]
) -> None:
    alice = make_user()
    if algorithm(alice) == "HS256":
        with pytest.raises(LegacyTokenError):
            verifier(settings).verify(token_of(alice))
        pytest.skip("local Supabase signs with the shared secret; legacy path checked")
    assert verifier(settings).verify(token_of(alice)) == tokens.Verified(alice.user_id, False)


def test_a_real_anonymous_token_is_verified_as_anonymous(
    settings: Settings, make_anon: Callable[[], Session]
) -> None:
    visitor = make_anon()
    if algorithm(visitor) == "HS256":
        pytest.skip("local Supabase signs with the shared secret")
    assert verifier(settings).verify(token_of(visitor)) == tokens.Verified(visitor.user_id, True)


def test_a_real_token_with_one_character_changed_is_refused(
    settings: Settings, make_user: Callable[[], Session]
) -> None:
    alice = make_user()
    if algorithm(alice) == "HS256":
        pytest.skip("local Supabase signs with the shared secret")
    token = token_of(alice)
    flipped = token[:-3] + ("AAA" if not token.endswith("AAA") else "BBB")
    with pytest.raises(TokenRefusedError):
        verifier(settings).verify(flipped)


def test_the_published_keys_hold_no_private_part(settings: Settings) -> None:
    fetched = tokens.fetch_jwks(settings.url)()
    assert all("d" not in key for key in fetched)

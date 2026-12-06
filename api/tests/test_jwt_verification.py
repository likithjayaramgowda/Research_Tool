"""Local token verification (open item 15): real ES256 keys, real signatures, no network."""

from __future__ import annotations

import base64
import json
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fake_supabase import ANON_KEY, URL, USER, FakeSupabase
from fastapi.testclient import TestClient
from jwt.algorithms import ECAlgorithm

from app import session, tokens
from app.main import app
from app.tokens import (
    KeysUnavailableError,
    LegacyTokenError,
    TokenRefusedError,
    Verifier,
)

ISSUER = f"{URL}/auth/v1"
KID = "key-1"


class Signer:
    """A signing key like Supabase's: the private half signs, only the public half is listed."""

    def __init__(self, kid: str = KID) -> None:
        self.kid = kid
        self.key = ec.generate_private_key(ec.SECP256R1())

    def jwk(self) -> dict[str, Any]:
        public = ECAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        return {**public, "kid": self.kid, "alg": "ES256", "use": "sig"}

    def token(self, **overrides: Any) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "aud": "authenticated",
            "sub": USER,
            "role": "authenticated",
            "is_anonymous": False,
            "iat": now,
            "exp": now + 3600,
            **overrides,
        }
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, self.key, algorithm="ES256", headers={"kid": self.kid})


class Keys:
    """A pretend JWKS endpoint that counts how often it is asked."""

    def __init__(self, *signers: Signer) -> None:
        self.signers = list(signers)
        self.fetches = 0
        self.down = False

    def __call__(self) -> list[dict[str, Any]]:
        self.fetches += 1
        if self.down:
            raise KeysUnavailableError("down")
        return [s.jwk() for s in self.signers]


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(*signers: Signer) -> tuple[Verifier, Keys, Clock]:
    keys, clock = Keys(*signers), Clock()
    return Verifier(ISSUER, keys, clock=clock), keys, clock


# ── a good token ────────────────────────────────────────────────────────────────────────────
def test_a_valid_token_gives_the_user_and_the_anonymous_flag() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    assert verifier.verify(signer.token()) == tokens.Verified(USER, False)
    assert verifier.verify(signer.token(is_anonymous=True)).is_anonymous is True


def test_a_missing_anonymous_claim_counts_as_anonymous() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    assert verifier.verify(signer.token(is_anonymous=None)).is_anonymous is True


# ── tokens that must be refused ─────────────────────────────────────────────────────────────
def refused(verifier: Verifier, token: str) -> None:
    with pytest.raises(TokenRefusedError):
        verifier.verify(token)


def test_an_expired_token_is_refused() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    refused(verifier, signer.token(iat=int(time.time()) - 7200, exp=int(time.time()) - 3600))


def test_a_token_a_few_seconds_past_expiry_is_still_inside_the_clock_leeway() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    assert verifier.verify(signer.token(exp=int(time.time()) - 2)).user_id == USER
    refused(verifier, signer.token(exp=int(time.time()) - 60))


def test_the_wrong_audience_is_refused() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    refused(verifier, signer.token(aud="somebody-else"))


def test_the_wrong_issuer_is_refused() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    refused(verifier, signer.token(iss="https://other.supabase.co/auth/v1"))


def test_a_token_missing_a_required_claim_is_refused() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    for claim in ("exp", "sub", "aud", "iss", "iat"):
        refused(verifier, signer.token(**{claim: None}))


def test_the_anon_or_service_role_is_not_a_user() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    refused(verifier, signer.token(role="anon"))
    refused(verifier, signer.token(role="service_role"))
    refused(verifier, signer.token(sub=""))


def test_a_tampered_payload_is_refused() -> None:
    signer = Signer()
    verifier, _, _ = make(signer)
    head, _, tail = signer.token().split(".")
    forged = (
        base64.urlsafe_b64encode(
            json.dumps(
                {
                    "iss": ISSUER,
                    "aud": "authenticated",
                    "sub": "someone-else",
                    "role": "authenticated",
                    "iat": int(time.time()),
                    "exp": int(time.time()) + 3600,
                }
            ).encode()
        )
        .rstrip(b"=")
        .decode()
    )
    refused(verifier, f"{head}.{forged}.{tail}")


def test_a_token_signed_by_a_different_key_with_the_same_id_is_refused() -> None:
    real, impostor = Signer(), Signer()
    verifier, _, _ = make(real)
    refused(verifier, impostor.token())


def test_an_unknown_key_id_is_refused_after_one_refetch() -> None:
    real, stranger = Signer(), Signer(kid="never-published")
    verifier, keys, _ = make(real)
    refused(verifier, stranger.token())
    assert keys.fetches == 1  # the first load already counted as the refetch


@pytest.mark.parametrize("garbage", ["", "a.b.c", "not a token", "a.b", "x" * 50])
def test_garbage_is_refused_without_fetching_keys(garbage: str) -> None:
    verifier, keys, _ = make(Signer())
    refused(verifier, garbage)
    assert keys.fetches == 0


def test_alg_none_and_a_forged_algorithm_are_refused() -> None:
    verifier, _, _ = make(Signer())

    def part(value: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    unsigned = (
        part({"alg": "none", "typ": "JWT", "kid": KID})
        + "."
        + part(
            {
                "iss": ISSUER,
                "aud": "authenticated",
                "sub": USER,
                "role": "authenticated",
                "exp": int(time.time()) + 3600,
                "iat": int(time.time()),
            }
        )
        + "."
    )
    refused(verifier, unsigned)


def test_a_token_naming_es256_cannot_be_checked_as_another_algorithm() -> None:
    """A key listed as ES256 must not accept an RS256 token that names the same key id."""
    from cryptography.hazmat.primitives.asymmetric import rsa

    verifier, _, _ = make(Signer())
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": "authenticated",
            "sub": USER,
            "role": "authenticated",
            "iat": now,
            "exp": now + 3600,
        },
        rsa_key,
        algorithm="RS256",
        headers={"kid": KID},
    )
    refused(verifier, token)


# ── the old shared secret ───────────────────────────────────────────────────────────────────
def test_a_token_signed_with_the_shared_secret_is_left_to_supabase_auth() -> None:
    verifier, keys, _ = make(Signer())
    legacy = jwt.encode({"sub": USER}, "x" * 40, algorithm="HS256")
    with pytest.raises(LegacyTokenError):
        verifier.verify(legacy)
    assert keys.fetches == 0


# ── the key cache ───────────────────────────────────────────────────────────────────────────
def test_keys_are_fetched_once_and_reused() -> None:
    signer = Signer()
    verifier, keys, _ = make(signer)
    for _ in range(5):
        verifier.verify(signer.token())
    assert keys.fetches == 1


def test_keys_are_fetched_again_after_the_ttl() -> None:
    signer = Signer()
    verifier, keys, clock = make(signer)
    verifier.verify(signer.token())
    clock.now += tokens.TTL_S + 1
    verifier.verify(signer.token())
    assert keys.fetches == 2


def test_a_rotation_is_picked_up_when_a_token_names_the_new_key() -> None:
    old, new = Signer("old"), Signer("new")
    verifier, keys, clock = make(old)
    verifier.verify(old.token())
    keys.signers = [old, new]  # Supabase publishes the new key (the old stays listed)
    clock.now += tokens.MIN_REFETCH_S + 1
    assert verifier.verify(new.token()).user_id == USER
    assert verifier.verify(old.token()).user_id == USER  # tokens already issued keep working
    assert keys.fetches == 2


def test_a_retired_key_stops_working_once_it_is_no_longer_listed() -> None:
    old, new = Signer("old"), Signer("new")
    verifier, keys, clock = make(old, new)
    verifier.verify(old.token())
    keys.signers = [new]
    clock.now += tokens.TTL_S + 1
    refused(verifier, old.token())


def test_forged_key_ids_cannot_make_the_api_hammer_supabase() -> None:
    verifier, keys, clock = make(Signer())
    stranger = Signer(kid="forged")
    for _ in range(50):
        refused(verifier, stranger.token())
        clock.now += 0.1
    assert keys.fetches == 1
    clock.now += tokens.MIN_REFETCH_S
    refused(verifier, stranger.token())
    assert keys.fetches == 2


def test_if_supabase_is_unreachable_the_cached_keys_keep_working() -> None:
    signer = Signer()
    verifier, keys, clock = make(signer)
    verifier.verify(signer.token())
    keys.down = True
    clock.now += tokens.TTL_S + 1
    assert verifier.verify(signer.token()).user_id == USER


def test_with_no_keys_and_no_supabase_it_fails_closed_as_unavailable() -> None:
    signer = Signer()
    verifier, keys, _ = make(signer)
    keys.down = True
    with pytest.raises(KeysUnavailableError):
        verifier.verify(signer.token())


def test_unusable_entries_in_the_key_list_are_ignored() -> None:
    signer = Signer()
    verifier = Verifier(
        ISSUER,
        lambda: [
            {"kid": "bad", "alg": "ES256", "kty": "EC"},
            {"alg": "HS256", "kid": "h"},
            signer.jwk(),
        ],
    )
    assert verifier.verify(signer.token()).user_id == USER


# ── wired into the API ──────────────────────────────────────────────────────────────────────
@pytest.fixture
def local_keys(supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch) -> Callable[..., str]:
    signer = Signer()
    verifier = Verifier(ISSUER, Keys(signer))
    monkeypatch.setattr(tokens, "verifier_for", lambda _url: verifier)  # type: ignore[arg-type]
    return signer.token


client = TestClient(app)
INTENT = "/api/v1/uploads/intent"
FILE = {"file_name": "A study.pdf", "size": 1234, "content_type": "application/pdf"}


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_a_signed_in_request_is_accepted_without_asking_supabase_auth(
    supabase: FakeSupabase, local_keys: Callable[..., str]
) -> None:
    response = client.post(INTENT, json=FILE, headers=auth(local_keys()))
    assert response.status_code == 201, response.text
    assert supabase.made("GET", "/auth/v1/user") == []


def test_the_users_token_is_what_the_database_calls_carry(
    supabase: FakeSupabase, local_keys: Callable[..., str]
) -> None:
    token = local_keys()
    client.post(INTENT, json=FILE, headers=auth(token))
    assert all(c.headers["Authorization"] == f"Bearer {token}" for c in supabase.calls)
    assert all(c.headers["apikey"] == ANON_KEY for c in supabase.calls)


def test_an_anonymous_token_is_refused_as_before(
    supabase: FakeSupabase, local_keys: Callable[..., str]
) -> None:
    response = client.post(INTENT, json=FILE, headers=auth(local_keys(is_anonymous=True)))
    assert (response.status_code, response.json()["detail"]["code"]) == (
        403,
        "anonymous_not_allowed",
    )
    assert supabase.calls == []


@pytest.mark.parametrize(
    "overrides",
    [{"exp": int(time.time()) - 3600, "iat": int(time.time()) - 7200}, {"aud": "x"}, {"iss": "x"}],
)
def test_a_bad_token_is_not_signed_in_and_touches_nothing(
    supabase: FakeSupabase, local_keys: Callable[..., str], overrides: dict[str, Any]
) -> None:
    response = client.post(INTENT, json=FILE, headers=auth(local_keys(**overrides)))
    assert (response.status_code, response.json()["detail"]["code"]) == (401, "not_signed_in")
    assert supabase.calls == []


def test_keys_that_cannot_be_fetched_are_a_502_not_a_login_failure(
    supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    keys = Keys(Signer())
    keys.down = True
    verifier = Verifier(ISSUER, keys)
    monkeypatch.setattr(tokens, "verifier_for", lambda _url: verifier)  # type: ignore[arg-type]
    token = Signer().token()
    response = client.post(INTENT, json=FILE, headers=auth(token))
    assert (response.status_code, response.json()["detail"]["code"]) == (
        502,
        "supabase_unavailable",
    )


def test_nothing_reads_the_shared_secret() -> None:
    for module in (session, tokens):
        source = Path(module.__file__ or "").read_text()
        assert not re.search(r"(environ|getenv)[^\n]*JWT_SECRET", source), module.__name__


def test_check_token_is_what_the_dependency_calls() -> None:
    assert session.check_token  # the seam the other tests replace

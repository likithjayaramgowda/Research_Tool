"""Checking a user's access token here, without asking Supabase Auth (open item 15, D28).

Supabase signs access tokens with a private key and publishes the matching PUBLIC keys at
`<project>/auth/v1/.well-known/jwks.json`. Anyone may read those; they can verify a token and
cannot make one. So the API checks the signature, the expiry, the audience and the issuer
itself, which removes a network round trip from every request. The shared `SUPABASE_JWT_SECRET`
is never used or held: whoever has it can sign a service-role token (D28).

What this does NOT do, by design: it cannot see that a session was signed out or a user deleted
before the token expires (up to an hour, open item 9). Row-level security still decides what
the token may touch.

Keys are cached. A token naming an unknown key id makes ONE refetch, and at most one every
MIN_REFETCH_S, so a stream of forged key ids cannot make the API hammer Supabase. A token signed
with the old shared secret (HS256) is not decided here: the caller asks Auth about it, so a
project that has not switched to signing keys, or one mid-rotation, keeps working.
"""

from __future__ import annotations

import json
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

import jwt

ALGORITHMS = ("ES256", "RS256")
AUDIENCE = "authenticated"
#: A cached key list is used for this long before it is fetched again (seconds).
TTL_S = 600.0
#: Between two refetches caused by unknown key ids (seconds).
MIN_REFETCH_S = 30.0
#: Allowed clock difference between Supabase and this server (seconds).
LEEWAY_S = 5
FETCH_TIMEOUT_S = 5.0

Jwk = dict[str, Any]
FetchKeys = Callable[[], list[Jwk]]


class TokenRefusedError(Exception):
    """The token is not a valid, current Supabase access token. Says nothing about why."""


class LegacyTokenError(Exception):
    """Signed with the shared secret (HS256): only Supabase Auth can check it."""


class KeysUnavailableError(Exception):
    """The public keys could not be fetched and none are cached."""


@dataclass(frozen=True)
class Verified:
    user_id: str
    is_anonymous: bool


def fetch_jwks(url: str) -> FetchKeys:
    """A fetcher for a project's published keys."""
    endpoint = f"{url.rstrip('/')}/auth/v1/.well-known/jwks.json"

    def fetch() -> list[Jwk]:
        try:
            with urllib.request.urlopen(endpoint, timeout=FETCH_TIMEOUT_S) as response:  # noqa: S310
                body: object = json.loads(response.read())
        except (OSError, ValueError) as error:
            raise KeysUnavailableError(type(error).__name__) from error
        listed = cast(dict[str, object], body).get("keys") if isinstance(body, dict) else None
        if not isinstance(listed, list):
            return []
        return [cast(Jwk, entry) for entry in cast(list[object], listed) if isinstance(entry, dict)]

    return fetch


@dataclass
class Verifier:
    issuer: str
    fetch: FetchKeys
    clock: Callable[[], float] = time.monotonic
    _keys: dict[str, tuple[str, jwt.PyJWK]] = field(
        default_factory=dict[str, tuple[str, jwt.PyJWK]], init=False
    )
    _fetched_at: float | None = field(default=None, init=False)
    _refetched_at: float | None = field(default=None, init=False)

    # ── keys ────────────────────────────────────────────────────────────────────────────────
    def _refresh(self) -> None:
        now = self.clock()
        try:
            listed = self.fetch()
        except KeysUnavailableError:
            if not self._keys:
                raise
            # Keep using the keys we have: Supabase keeps old keys listed through a rotation.
            self._fetched_at = now - TTL_S + 60.0  # try again in a minute
            return
        keys: dict[str, tuple[str, jwt.PyJWK]] = {}
        for entry in listed:
            kid = entry.get("kid")
            listed_alg = entry.get("alg")
            if isinstance(kid, str) and listed_alg in ALGORITHMS:
                try:
                    keys[kid] = (listed_alg, jwt.PyJWK(entry))
                except (jwt.PyJWTError, TypeError, ValueError, KeyError):
                    continue  # an unusable entry never breaks the others
        self._keys = keys
        self._fetched_at = now
        self._refetched_at = now  # a fresh list: no second fetch for the same unknown key

    def _key(self, kid: str) -> tuple[str, jwt.PyJWK] | None:
        now = self.clock()
        if self._fetched_at is None or now - self._fetched_at >= TTL_S:
            self._refresh()
        if kid in self._keys:
            return self._keys[kid]
        # Unknown key id: a rotation may have happened. One refetch, rate-limited.
        if self._refetched_at is None or now - self._refetched_at >= MIN_REFETCH_S:
            self._refetched_at = now
            self._refresh()
        return self._keys.get(kid)

    # ── tokens ──────────────────────────────────────────────────────────────────────────────
    def verify(self, token: str) -> Verified:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as error:
            raise TokenRefusedError from error
        alg = header.get("alg")
        if alg == "HS256":
            raise LegacyTokenError
        kid = header.get("kid")
        if alg not in ALGORITHMS or not isinstance(kid, str):
            raise TokenRefusedError
        found = self._key(kid)
        # The algorithm is the KEY's, as Supabase listed it, never just what the token claims:
        # a token may not pick how it is checked (algorithm confusion).
        if found is None or found[0] != alg:
            raise TokenRefusedError
        try:
            claims = jwt.decode(
                token,
                found[1].key,
                algorithms=[found[0]],
                audience=AUDIENCE,
                issuer=self.issuer,
                leeway=LEEWAY_S,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except (jwt.PyJWTError, TypeError, ValueError) as error:
            raise TokenRefusedError from error
        subject = claims.get("sub")
        if claims.get("role") != "authenticated" or not isinstance(subject, str) or not subject:
            raise TokenRefusedError
        # Supabase sets is_anonymous on every token; a missing claim is treated as anonymous.
        return Verified(subject, claims.get("is_anonymous") is not False)


_verifiers: dict[str, Verifier] = {}


def verifier_for(url: str) -> Verifier:
    """One verifier (and key cache) per project URL, for the life of the process."""
    if url not in _verifiers:
        _verifiers[url] = Verifier(f"{url.rstrip('/')}/auth/v1", fetch_jwks(url))
    return _verifiers[url]

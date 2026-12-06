"""Who is calling, for the endpoints that need a signed-in (not anonymous) user."""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header

from app import tokens
from app.errors import api_error
from app.keep_alive import SupabaseTarget, load_target
from app.supabase import Connection, SupabaseError, UserSupabase

# The characters a JWT is made of. Anything else is refused before it goes near a header.
_BEARER = re.compile(r"Bearer ([A-Za-z0-9_.\-]+)")


def bearer_token(authorization: str | None) -> str | None:
    match = _BEARER.fullmatch(authorization or "")
    return match.group(1) if match else None


@dataclass(frozen=True)
class SignedIn:
    user_id: str
    db: UserSupabase


def identify(db: UserSupabase) -> str:
    """The caller's user id, refusing invalid tokens and anonymous demo sessions (D8)."""
    try:
        user = db.user()
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error
    if user is None:
        raise api_error("not_signed_in")
    if user.is_anonymous:
        raise api_error("anonymous_not_allowed")
    return user.id


def check_token(token: str, target: SupabaseTarget, db: UserSupabase) -> str:
    """The caller's user id after checking the token LOCALLY against Supabase's public keys.

    Only a token signed with the old shared secret is still sent to Supabase Auth, since only
    Auth can check it (ADR 0019). Everything else costs no network round trip.
    """
    try:
        found = tokens.verifier_for(target.url).verify(token)
    except tokens.LegacyTokenError:
        return identify(db)
    except tokens.TokenRefusedError as error:
        raise api_error("not_signed_in") from error
    except tokens.KeysUnavailableError as error:
        raise api_error("supabase_unavailable") from error
    if found.is_anonymous:
        raise api_error("anonymous_not_allowed")
    return found.user_id


def connect(target: SupabaseTarget) -> Connection:
    return Connection(target.url)


def signed_in_user(
    authorization: Annotated[str | None, Header()] = None,
) -> Iterator[SignedIn]:
    """FastAPI dependency: the verified caller, with a Supabase connection acting as them."""
    token = bearer_token(authorization)
    if token is None:
        raise api_error("not_signed_in")
    target = load_target(os.environ)
    if target is None:
        raise api_error("not_configured")
    connection = connect(target)
    try:
        db = UserSupabase(target.url, target.anon_key, token, connection.send)
        yield SignedIn(user_id=check_token(token, target, db), db=db)
    finally:
        connection.close()


CurrentUser = Annotated[SignedIn, Depends(signed_in_user)]

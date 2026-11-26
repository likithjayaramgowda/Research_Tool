"""Turnstile in front of sign-in (D8) and Google's scopes (D6), checked against local Auth.

Which way the captcha tests expect things to go depends on the secret local Auth is actually
running with, read from its container: Cloudflare publishes an always-pass and an always-fail
TEST secret. The normal run uses always-pass (supabase/.env, or the CI job's environment). CI
also has a job that starts Supabase with the always-fail secret and runs only this file, so both
published keys are exercised on every push.

These tests need network access: GoTrue verifies every token with Cloudflare, test keys included.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from supa import (
    TURNSTILE_ALWAYS_FAIL_SECRET,
    TURNSTILE_ALWAYS_PASS_SECRET,
    TURNSTILE_TEST_TOKEN,
    CaptchaSecretKind,
    NotLocalError,
    Row,
    Settings,
    captcha,
    captcha_secret_kind,
    container_env,
    container_name,
    jwt_claims,
    parse_env_lines,
)

SUPABASE_DIR = Path(__file__).resolve().parents[2]
# D6: the most LitLens may ever ask Google for.
BASIC_SCOPES = frozenset({"openid", "email", "profile"})


# ── helpers (no network) ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("secret", "kind"),
    [
        (TURNSTILE_ALWAYS_PASS_SECRET, "always-pass"),
        (TURNSTILE_ALWAYS_FAIL_SECRET, "always-fail"),
        ("env(SUPABASE_AUTH_CAPTCHA_SECRET)", "unsubstituted"),
        ("", "missing"),
        ("0x4AAAA-something-real", "other"),
    ],
)
def test_captcha_secret_kind(secret: str, kind: CaptchaSecretKind) -> None:
    assert captcha_secret_kind({"GOTRUE_SECURITY_CAPTCHA_SECRET": secret}) == kind


def test_captcha_secret_kind_without_the_variable() -> None:
    assert captcha_secret_kind({}) == "missing"


def test_parse_env_lines_keeps_equals_signs_in_values() -> None:
    assert parse_env_lines("A=1\nB=x=y\n\nnot-a-pair\n") == {"A": "1", "B": "x=y"}


def test_container_name_names_each_service(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text('project_id = "litlens"\n')
    assert container_name(config, "auth") == "supabase_auth_litlens"
    assert container_name(config, "db") == "supabase_db_litlens"


def test_container_name_needs_a_project_id(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text("")
    with pytest.raises(NotLocalError, match="auth container"):
        container_name(config, "auth")


def test_captcha_puts_the_token_where_gotrue_reads_it() -> None:
    assert captcha() == {"gotrue_meta_security": {"captcha_token": TURNSTILE_TEST_TOKEN}}


# ── against local Auth ──────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
def secret_kind() -> CaptchaSecretKind:
    env = container_env(container_name(SUPABASE_DIR / "config.toml", "auth"))
    return captcha_secret_kind(env)


def _anonymous_sign_in(settings: Settings, body: Row) -> httpx2.Response:
    return httpx2.post(
        f"{settings.url}/auth/v1/signup",
        headers={"apikey": settings.anon_key},
        json=body,
        timeout=30,
    )


def test_local_auth_runs_with_a_published_test_secret(secret_kind: CaptchaSecretKind) -> None:
    assert secret_kind in ("always-pass", "always-fail"), (
        f"Local Auth's captcha secret is {secret_kind!r}. Set SUPABASE_AUTH_CAPTCHA_SECRET to "
        "Turnstile's always-pass test secret in supabase/.env (see .env.example), then run "
        "`supabase stop && supabase start` so Auth picks it up."
    )


def test_anonymous_sign_in_without_a_token_is_refused(settings: Settings) -> None:
    """D8: no Turnstile, no session, whichever test secret is configured."""
    response = _anonymous_sign_in(settings, {})
    assert response.status_code == 400
    assert response.json()["error_code"] == "captcha_failed"


def test_anonymous_sign_in_with_the_test_token(
    settings: Settings, secret_kind: CaptchaSecretKind
) -> None:
    """Always-pass accepts the dummy token; always-fail refuses it, so the check is real."""
    response = _anonymous_sign_in(settings, captcha())
    if secret_kind == "always-fail":
        assert response.status_code == 400
        assert response.json()["error_code"] == "captcha_failed"
    else:
        assert response.status_code == 200
        assert jwt_claims(response.json()["access_token"])["is_anonymous"] is True


def test_password_sign_in_without_a_token_is_refused(settings: Settings) -> None:
    response = httpx2.post(
        f"{settings.url}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": settings.anon_key},
        json={"email": "user-a@litlens.test", "password": "local-test-password"},
        timeout=30,
    )
    assert response.status_code == 400
    assert response.json()["error_code"] == "captcha_failed"


def test_google_is_asked_for_basic_scopes_only(settings: Settings) -> None:
    """D6: the redirect to Google requests nothing beyond openid, email and profile.

    This stops at the redirect, so it needs no Google client: the client id may be a
    placeholder. The real consent screen is checked by hand (see the slice 0.4 report).
    """
    response = httpx2.get(
        f"{settings.url}/auth/v1/authorize",
        params={"provider": "google", "redirect_to": "http://127.0.0.1:3000/auth/callback"},
        headers={"apikey": settings.anon_key},
        follow_redirects=False,
        timeout=30,
    )
    assert response.status_code in (302, 303)
    location = urlsplit(response.headers["location"])
    assert location.hostname == "accounts.google.com"
    scopes = set(parse_qs(location.query)["scope"][0].split())
    assert scopes <= BASIC_SCOPES, f"asks Google for more than D6 allows: {scopes - BASIC_SCOPES}"

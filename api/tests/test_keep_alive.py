"""The daily keep-alive (R12): who may call it, what it queries, and how it fails."""

import urllib.error
import urllib.request

import pytest
from fastapi.testclient import TestClient

from app import keep_alive
from app.keep_alive import SupabaseTarget, is_authorized, keep_alive_request, load_target
from app.main import app

SECRET = "s3cretValueOf20chars"
TARGET = SupabaseTarget(url="https://example.supabase.co", anon_key="anon-public-key")
ENV = {
    "CRON_SECRET": SECRET,
    "NEXT_PUBLIC_SUPABASE_URL": "https://example.supabase.co/",
    "NEXT_PUBLIC_SUPABASE_ANON_KEY": "anon-public-key",
}

client = TestClient(app)


# ── is_authorized ─────────────────────────────────────────────────────────────────────────


def test_the_exact_bearer_header_is_authorized() -> None:
    assert is_authorized(f"Bearer {SECRET}", SECRET)


@pytest.mark.parametrize(
    "header",
    [
        None,
        "",
        SECRET,  # no "Bearer " prefix
        f"bearer {SECRET}",
        f"Bearer {SECRET}x",
        f"Bearer {SECRET[:-1]}",
        "Bearer ",
    ],
)
def test_anything_else_is_refused(header: str | None) -> None:
    assert not is_authorized(header, SECRET)


@pytest.mark.parametrize("secret", [None, ""])
def test_with_no_secret_set_everything_is_refused(secret: str | None) -> None:
    """Fail closed: an unset CRON_SECRET must not turn into "Bearer " matching "Bearer "."""
    assert not is_authorized("Bearer ", secret)
    assert not is_authorized("Bearer None", secret)
    assert not is_authorized(None, secret)


# ── load_target and the request ───────────────────────────────────────────────────────────


def test_load_target_reads_the_web_apps_public_settings() -> None:
    assert load_target(ENV) == TARGET  # trailing slash removed


@pytest.mark.parametrize("missing", ["NEXT_PUBLIC_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_ANON_KEY"])
def test_load_target_is_none_when_a_setting_is_missing(missing: str) -> None:
    assert load_target({k: v for k, v in ENV.items() if k != missing}) is None
    assert load_target({**ENV, missing: "  "}) is None


def test_the_query_is_one_id_from_eval_runs_with_only_the_public_key() -> None:
    request = keep_alive_request(TARGET)
    assert request.get_method() == "GET"
    assert request.full_url == "https://example.supabase.co/rest/v1/eval_runs?select=id&limit=1"
    headers = {k.lower(): v for k, v in request.header_items()}
    assert headers["apikey"] == "anon-public-key"
    assert "authorization" not in headers  # never a user's or a privileged token


# ── ping_database ─────────────────────────────────────────────────────────────────────────


def test_ping_returns_the_status() -> None:
    seen: list[str] = []

    def send(request: urllib.request.Request) -> int:
        seen.append(request.full_url)
        return 200

    assert keep_alive.ping_database(TARGET, send) == 200
    assert seen == [keep_alive_request(TARGET).full_url]


@pytest.mark.parametrize(
    "error", [urllib.error.URLError("no route"), TimeoutError(), ConnectionResetError()]
)
def test_ping_returns_none_when_supabase_is_unreachable(error: Exception) -> None:
    def send(request: urllib.request.Request) -> int:
        raise error

    assert keep_alive.ping_database(TARGET, send) is None


# ── the endpoint ──────────────────────────────────────────────────────────────────────────


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    for name, value in ENV.items():
        monkeypatch.setenv(name, value)
    return monkeypatch


def _stub_ping(monkeypatch: pytest.MonkeyPatch, status: int | None) -> list[SupabaseTarget]:
    calls: list[SupabaseTarget] = []

    def fake(target: SupabaseTarget) -> int | None:
        calls.append(target)
        return status

    monkeypatch.setattr(keep_alive, "ping_database", fake)
    return calls


def test_endpoint_runs_the_query_for_vercels_cron(env: pytest.MonkeyPatch) -> None:
    calls = _stub_ping(env, 200)
    response = client.get("/api/v1/cron/keep-alive", headers={"Authorization": f"Bearer {SECRET}"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert calls == [TARGET]


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Bearer wrong"},
        {"Authorization": f"Bearer {SECRET}extra"},
        {"Authorization": f"BEARER {SECRET.upper()}"},
    ],
)
def test_endpoint_refuses_anyone_else_without_touching_the_database(
    env: pytest.MonkeyPatch, headers: dict[str, str]
) -> None:
    calls = _stub_ping(env, 200)
    response = client.get("/api/v1/cron/keep-alive", headers=headers)
    assert response.status_code == 401
    assert calls == []


def test_endpoint_refuses_everything_when_cron_secret_is_unset(env: pytest.MonkeyPatch) -> None:
    env.delenv("CRON_SECRET")
    calls = _stub_ping(env, 200)
    response = client.get("/api/v1/cron/keep-alive", headers={"Authorization": "Bearer "})
    assert response.status_code == 401
    assert calls == []


def test_endpoint_refuses_everything_when_cron_secret_is_empty(env: pytest.MonkeyPatch) -> None:
    """An empty CRON_SECRET in Vercel must not make the bare header "Bearer " a password."""
    env.setenv("CRON_SECRET", "")
    calls = _stub_ping(env, 200)
    response = client.get("/api/v1/cron/keep-alive", headers={"Authorization": "Bearer "})
    assert response.status_code == 401
    assert calls == []


def test_endpoint_says_when_supabase_is_not_configured(env: pytest.MonkeyPatch) -> None:
    env.delenv("NEXT_PUBLIC_SUPABASE_URL")
    calls = _stub_ping(env, 200)
    response = client.get("/api/v1/cron/keep-alive", headers={"Authorization": f"Bearer {SECRET}"})
    assert response.status_code == 503
    assert calls == []


@pytest.mark.parametrize(
    ("status", "detail"),
    [
        (None, "Supabase could not be reached."),
        (401, "Supabase answered with status 401."),
        (500, "Supabase answered with status 500."),
        (301, "Supabase answered with status 301."),
    ],
)
def test_endpoint_reports_a_database_that_did_not_answer(
    env: pytest.MonkeyPatch, status: int | None, detail: str
) -> None:
    _stub_ping(env, status)
    response = client.get("/api/v1/cron/keep-alive", headers={"Authorization": f"Bearer {SECRET}"})
    assert response.status_code == 502
    assert response.json() == {"detail": detail}

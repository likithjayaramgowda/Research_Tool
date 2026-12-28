"""Helpers for the isolation tests: settings, the service-role guard, and a thin Supabase client.

The client calls Supabase's HTTP endpoints directly (PostgREST for tables, Storage for files,
GoTrue for sign-in) instead of going through supabase-py. That keeps every request visible:
which key and which JWT were sent, and what status code came back. Each request carries the
public anon key plus, when signed in, the session's own access token, exactly like the browser.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
import tomllib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlsplit

import httpx2

# Environment variable names that hold a privileged key in Supabase tooling.
SERVICE_ROLE_ENV_NAMES = frozenset(
    {"SUPABASE_SERVICE_ROLE_KEY", "SERVICE_ROLE_KEY", "SUPABASE_SECRET_KEY"}
)

Row = dict[str, Any]


class ServiceRoleKeyPresentError(RuntimeError):
    """A privileged key is in the environment, so the test results could not be trusted."""


def jwt_claims(token: str) -> dict[str, Any]:
    """Decode a JWT's payload without verifying its signature.

    Supabase verifies the signature on every request. Here we only read the claims (role,
    is_anonymous, sub) to check that each test session is what it claims to be.
    """
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("not a JWT: expected three dot-separated parts")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    claims = json.loads(base64.urlsafe_b64decode(payload))
    if not isinstance(claims, dict):
        raise ValueError("JWT payload is not a JSON object")
    return cast(dict[str, Any], claims)


def is_privileged_key(value: str) -> bool:
    """True for a service-role JWT or a new-style secret key (sb_secret_…)."""
    if value.startswith("sb_secret_"):
        return True
    try:
        return jwt_claims(value).get("role") == "service_role"
    except ValueError:  # not a JWT at all (also covers bad base64, bad JSON, bad UTF-8)
        return False


def find_service_role_keys(environ: Mapping[str, str]) -> list[str]:
    """Names of environment variables that are named for, or contain, a privileged key."""
    return sorted(
        name
        for name, value in environ.items()
        if name in SERVICE_ROLE_ENV_NAMES or is_privileged_key(value)
    )


def assert_no_service_role(environ: Mapping[str, str]) -> None:
    """Refuse to run if a privileged key is anywhere in the environment.

    The service role bypasses RLS. If any request in this suite were sent with it, every
    isolation test would pass while proving nothing. So the suite stops before it starts.
    """
    found = find_service_role_keys(environ)
    if found:
        raise ServiceRoleKeyPresentError(
            "Refusing to run the isolation tests: a service-role key is in the environment "
            f"({', '.join(found)}). These tests must run with the public anon key only; "
            "unset those variables and run again."
        )


class NotLocalError(RuntimeError):
    """The tests are pointed at something other than a local (or CI) Supabase."""


LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def assert_local_target(url: str) -> None:
    """Refuse to run against anything but a Supabase on this machine.

    The suite signs users up, and the race test commits to the database it runs in. Neither may
    ever reach the hosted project, so a non-local URL stops the run.
    """
    host = urlsplit(url).hostname
    if host not in LOCAL_HOSTS:
        raise NotLocalError(
            f"Refusing to run the isolation tests against {url!r}: they sign users up and the "
            "race test commits to the database. Point them at a local Supabase "
            "(`supabase start`), which is also what CI uses."
        )


# What would let a pgTAP file change the database it runs in. Ending the transaction (commit,
# or a bare `end;`) is checked outside function bodies, where `end;` only closes a PL/pgSQL
# block. Reaching out of the transaction is checked everywhere: dblink and pg_background open a
# second connection, and psql meta-commands such as \c or \! leave SQL altogether.
_PGTAP_ENDS = re.compile(r"\bcommit\b|^\s*end\s*;", re.IGNORECASE | re.MULTILINE)
_PGTAP_ESCAPES = re.compile(r"\bdblink|\bpg_background|^\s*\\", re.IGNORECASE | re.MULTILINE)
_DOLLAR_QUOTED = re.compile(r"(\$[a-z_]*\$).*?\1", re.IGNORECASE | re.DOTALL)


def pgtap_remote_hazards(sql: str) -> list[str]:
    """Reasons a pgTAP file could leave changes behind in the database it runs in.

    `supabase test db --remote` runs every .sql file under supabase/tests against the HOSTED
    project, so each file must be one transaction that is rolled back: it opens with `begin;`,
    closes with `rollback;`, and nothing in between commits or escapes. An empty list is safe.
    Comments are ignored, so a comment may still mention the words.
    """
    code = re.sub(r"/\*.*?\*/", " ", sql, flags=re.DOTALL)
    code = re.sub(r"--[^\n]*", "", code)
    outside_bodies = _DOLLAR_QUOTED.sub("$body$", code)
    statements = [part.strip().lower() for part in outside_bodies.split(";") if part.strip()]
    problems: list[str] = []
    if not statements or statements[0] != "begin":
        problems.append("does not open with begin;")
    if not statements or statements[-1] != "rollback":
        problems.append("does not close with rollback;")
    for pattern, text in ((_PGTAP_ENDS, outside_bodies), (_PGTAP_ESCAPES, code)):
        problems.extend(
            f"escapes its transaction: {match.group(0).strip()!r}"
            for match in pattern.finditer(text)
        )
    return problems


def container_name(config_path: Path, service: str) -> str:
    """A local Supabase container's name, from project_id in supabase/config.toml.

    The Supabase CLI names each one supabase_<service>_<project_id> (db, auth, ...), so renaming
    the project renames them.
    """
    try:
        project_id = tomllib.loads(config_path.read_text()).get("project_id")
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise NotLocalError(f"Cannot read project_id from {config_path}: {error}") from error
    if not isinstance(project_id, str) or not project_id:
        raise NotLocalError(
            f"{config_path} has no project_id, so the {service} container's "
            f"name (supabase_{service}_<project_id>) cannot be worked out."
        )
    return f"supabase_{service}_{project_id}"


def db_container_name(config_path: Path) -> str:
    """The local database container's name: supabase_db_<project_id>."""
    return container_name(config_path, "db")


# Cloudflare's published Turnstile TEST secrets. Never real credentials.
TURNSTILE_ALWAYS_PASS_SECRET = "1x0000000000000000000000000000000AA"
TURNSTILE_ALWAYS_FAIL_SECRET = "2x0000000000000000000000000000000AA"

CaptchaSecretKind = Literal["always-pass", "always-fail", "unsubstituted", "missing", "other"]


def captcha_secret_kind(container_env: Mapping[str, str]) -> CaptchaSecretKind:
    """Which captcha secret local Auth is running with, without ever returning the value.

    "unsubstituted" catches a quiet failure: when SUPABASE_AUTH_CAPTCHA_SECRET is unset, the
    Supabase CLI passes the literal text `env(SUPABASE_AUTH_CAPTCHA_SECRET)` to Auth as the
    secret, and every captcha (so every sign-in) then fails with an unhelpful message.
    """
    secret = container_env.get("GOTRUE_SECURITY_CAPTCHA_SECRET")
    if not secret:
        return "missing"
    if secret.startswith("env("):
        return "unsubstituted"
    if secret == TURNSTILE_ALWAYS_PASS_SECRET:
        return "always-pass"
    if secret == TURNSTILE_ALWAYS_FAIL_SECRET:
        return "always-fail"
    return "other"


def parse_env_lines(lines: str) -> dict[str, str]:
    """`NAME=value` lines (as `docker inspect` prints a container's env) into a dict."""
    env: dict[str, str] = {}
    for line in lines.splitlines():
        name, sep, value = line.partition("=")
        if sep:
            env[name] = value
    return env


def container_env(name: str) -> dict[str, str]:
    """A running container's environment variables, read with `docker inspect`."""
    run = subprocess.run(
        ["docker", "inspect", "--format", "{{range .Config.Env}}{{println .}}{{end}}", name],
        capture_output=True,
        text=True,
        check=True,
    )
    return parse_env_lines(run.stdout)


def _container_is_running(name: str) -> bool:
    run = subprocess.run(
        ["docker", "inspect", "--format", "{{.State.Running}}", name],
        capture_output=True,
        text=True,
        check=False,
    )
    return run.returncode == 0 and run.stdout.strip() == "true"


def local_db_container(
    config_path: Path, is_running: Callable[[str], bool] = _container_is_running
) -> str:
    """The running local database container, or an error that says why there isn't one."""
    name = db_container_name(config_path)
    if not is_running(name):
        raise NotLocalError(
            f"No running Docker container named {name!r}. The name comes from project_id in "
            f"{config_path}; start Supabase with `supabase start`, and if project_id was "
            "changed, restart Supabase so the container is renamed to match."
        )
    return name


@dataclass(frozen=True)
class Settings:
    """Where the local Supabase is, and its public anon key."""

    url: str
    anon_key: str


def _supabase_status_json() -> str:
    return subprocess.run(
        ["supabase", "status", "-o", "json"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def load_settings(
    environ: Mapping[str, str],
    status_json: Callable[[], str] = _supabase_status_json,
) -> Settings:
    """Read SUPABASE_URL and SUPABASE_ANON_KEY, or ask the local Supabase CLI for them.

    From the CLI's status output only the API URL and the anon key are taken; everything else
    (including the service-role key it also prints) is discarded and never stored.
    """
    url = environ.get("SUPABASE_URL")
    anon_key = environ.get("SUPABASE_ANON_KEY")
    if not (url and anon_key):
        status = cast(dict[str, str], json.loads(status_json()))
        url, anon_key = status["API_URL"], status["ANON_KEY"]
    if is_privileged_key(anon_key) or jwt_claims(anon_key).get("role") != "anon":
        raise ServiceRoleKeyPresentError("SUPABASE_ANON_KEY is not the public anon key.")
    return Settings(url=url.rstrip("/"), anon_key=anon_key)


@dataclass(frozen=True)
class Result:
    """What came back from one request."""

    status: int
    rows: list[Row]
    #: Rows changed by an UPDATE or DELETE, from PostgREST's Content-Range header.
    affected: int | None
    #: Postgres error code (42501 = insufficient privilege / RLS violation), if any.
    code: str | None
    #: A function's return value, when an RPC returns a single value rather than rows.
    value: Any = None


def parse_response(response: httpx2.Response) -> Result:
    affected: int | None = None
    content_range = response.headers.get("content-range")
    if content_range and "/" in content_range:
        total = content_range.rsplit("/", 1)[1]
        affected = int(total) if total.isdigit() else None
    rows: list[Row] = []
    code: str | None = None
    value: Any = None
    if response.content:
        body = response.json()
        if response.is_error:
            # PostgREST error bodies: {"code": ..., "message": ..., "details": ..., "hint": ...}
            if isinstance(body, dict):
                code = cast(Row, body).get("code")
        elif isinstance(body, list):
            rows = cast(list[Row], body)
        else:
            value = body  # a function's return value: a number, an object, ...
    return Result(status=response.status_code, rows=rows, affected=affected, code=code, value=value)


def eq_filters(filters: Mapping[str, str]) -> dict[str, str]:
    return {column: f"eq.{value}" for column, value in filters.items()}


class Session:
    """One caller: a signed-in user, an anonymous demo session, or nobody (anon key only)."""

    def __init__(self, settings: Settings, access_token: str | None = None) -> None:
        self.access_token = access_token
        self.base_url = settings.url
        self.anon_key = settings.anon_key
        headers = {"apikey": settings.anon_key}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        self._http = httpx2.Client(base_url=settings.url, headers=headers, timeout=30)

    @property
    def claims(self) -> dict[str, Any]:
        if self.access_token is None:
            return {}
        return jwt_claims(self.access_token)

    @property
    def user_id(self) -> str:
        return str(self.claims["sub"])

    def close(self) -> None:
        self._http.close()

    # ── tables (PostgREST) ──────────────────────────────────────────────────────────────────
    def select(self, table: str, filters: Mapping[str, str] | None = None) -> Result:
        params = {"select": "*", **eq_filters(filters or {})}
        return parse_response(self._http.get(f"/rest/v1/{table}", params=params))

    def insert(self, table: str, row: Row) -> Result:
        response = self._http.post(
            f"/rest/v1/{table}", json=row, headers={"Prefer": "return=minimal"}
        )
        return parse_response(response)

    def upsert(self, table: str, row: Row, on_conflict: str) -> Result:
        """Insert, or replace the row that has the same `on_conflict` column."""
        response = self._http.post(
            f"/rest/v1/{table}",
            params={"on_conflict": on_conflict},
            json=row,
            headers={"Prefer": "resolution=merge-duplicates,return=minimal"},
        )
        return parse_response(response)

    def update(self, table: str, filters: Mapping[str, str], values: Row) -> Result:
        response = self._http.patch(
            f"/rest/v1/{table}",
            params=eq_filters(filters),
            json=values,
            headers={"Prefer": "return=minimal, count=exact"},
        )
        return parse_response(response)

    def delete(self, table: str, filters: Mapping[str, str]) -> Result:
        response = self._http.delete(
            f"/rest/v1/{table}",
            params=eq_filters(filters),
            headers={"Prefer": "return=minimal, count=exact"},
        )
        return parse_response(response)

    def rpc(self, function: str, args: Row) -> Result:
        """Call a database function through PostgREST, as the API will."""
        return parse_response(self._http.post(f"/rest/v1/rpc/{function}", json=args))

    def raw_rpc(self, function: str, args: Row) -> httpx2.Response:
        """The same call, returning the raw response so a test can read the whole body."""
        return self._http.post(f"/rest/v1/rpc/{function}", json=args)

    # ── files (Storage) ─────────────────────────────────────────────────────────────────────
    def upload(
        self,
        bucket: str,
        path: str,
        data: bytes,
        content_type: str = "application/pdf",
        upsert: bool = False,
    ) -> int:
        response = self._http.post(
            f"/storage/v1/object/{bucket}/{path}",
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "true" if upsert else "false"},
        )
        return response.status_code

    def sign_upload(self, bucket: str, path: str) -> tuple[int, str]:
        """Ask for a one-time upload URL; returns the status and the URL (or "")."""
        response = self._http.post(f"/storage/v1/object/upload/sign/{bucket}/{path}", json={})
        if response.status_code != 200:
            return response.status_code, ""
        return 200, f"{self.base_url}/storage/v1{response.json()['url']}"

    def put_signed(self, url: str, data: bytes) -> int:
        """Upload through a signed URL as a browser does: no session, just the URL's token."""
        headers = {"apikey": self.anon_key, "Content-Type": "application/pdf"}
        return httpx2.put(url, content=data, headers=headers, timeout=30).status_code

    def sign_download(self, bucket: str, path: str) -> tuple[int, str]:
        """Ask for a short-lived download URL, as the PDF viewer does; (status, URL or "")."""
        response = self._http.post(
            f"/storage/v1/object/sign/{bucket}/{path}", json={"expiresIn": 60}
        )
        if response.status_code != 200:
            return response.status_code, ""
        return 200, f"{self.base_url}/storage/v1{response.json()['signedURL']}"

    def get_signed(self, url: str) -> tuple[int, bytes]:
        """Follow a signed URL as anyone holding it would: no session, no key."""
        response = httpx2.get(url, timeout=30)
        return response.status_code, response.content

    def download(self, bucket: str, path: str) -> tuple[int, bytes]:
        response = self._http.get(f"/storage/v1/object/{bucket}/{path}")
        return response.status_code, response.content

    def download_public(self, bucket: str, path: str) -> int:
        return self._http.get(f"/storage/v1/object/public/{bucket}/{path}").status_code

    def list_folder(self, bucket: str, folder: str) -> tuple[int, list[str]]:
        response = self._http.post(
            f"/storage/v1/object/list/{bucket}", json={"prefix": folder, "limit": 100}
        )
        if response.status_code != 200:
            return response.status_code, []
        entries = cast(list[Row], response.json())
        return 200, [str(entry["name"]) for entry in entries]

    def remove(self, bucket: str, paths: list[str]) -> list[str]:
        """Delete files; returns the paths actually deleted (RLS hides the rest silently)."""
        response = self._http.request(
            "DELETE", f"/storage/v1/object/{bucket}", json={"prefixes": paths}
        )
        if response.status_code != 200:
            return []
        return [str(entry["name"]) for entry in cast(list[Row], response.json())]


# Captcha (slice 0.4, D8). Local Auth checks a Cloudflare Turnstile token on every sign-up,
# anonymous sign-in and password sign-in. Locally and in CI it is configured with Turnstile's
# published always-pass TEST secret, which accepts this published dummy token; a real secret
# rejects it. GoTrue still sends the token to Cloudflare to verify, so these tests need network.
TURNSTILE_TEST_TOKEN = "XXXX.DUMMY.TOKEN.XXXX"


def captcha(token: str = TURNSTILE_TEST_TOKEN) -> Row:
    """The body field GoTrue reads a captcha token from."""
    return {"gotrue_meta_security": {"captcha_token": token}}


def sign_in_with_password(settings: Settings, email: str, password: str) -> str:
    """A real sign-in through Supabase Auth; returns the session's access token (a JWT)."""
    response = httpx2.post(
        f"{settings.url}/auth/v1/token",
        params={"grant_type": "password"},
        headers={"apikey": settings.anon_key},
        json={"email": email, "password": password, **captcha()},
        timeout=30,
    )
    response.raise_for_status()
    return str(response.json()["access_token"])


def sign_up_with_password(settings: Settings, email: str, password: str) -> str:
    """Create a brand-new real user (email confirmation is off locally); returns the token."""
    response = httpx2.post(
        f"{settings.url}/auth/v1/signup",
        headers={"apikey": settings.anon_key},
        json={"email": email, "password": password, **captcha()},
        timeout=30,
    )
    response.raise_for_status()
    return str(response.json()["access_token"])


def anonymous_session(settings: Settings) -> Row:
    """An anonymous sign-in, as the demo does (D8); returns the whole session from Auth."""
    response = httpx2.post(
        f"{settings.url}/auth/v1/signup",
        headers={"apikey": settings.anon_key},
        json=captcha(),
        timeout=30,
    )
    response.raise_for_status()
    return cast(Row, response.json())


def sign_in_anonymously(settings: Settings) -> str:
    """An anonymous sign-in; returns just the access token."""
    return str(anonymous_session(settings)["access_token"])


def update_user(settings: Settings, access_token: str, changes: Row) -> Row:
    """PUT /auth/v1/user as that session (what supabase.auth.updateUser does); returns the user."""
    response = httpx2.put(
        f"{settings.url}/auth/v1/user",
        headers={"apikey": settings.anon_key, "Authorization": f"Bearer {access_token}"},
        json=changes,
        timeout=30,
    )
    response.raise_for_status()
    return cast(Row, response.json())


def refresh_session(settings: Settings, refresh_token: str) -> Row:
    """Spend a refresh token for a new session, as the app's proxy does when a token expires."""
    response = httpx2.post(
        f"{settings.url}/auth/v1/token",
        params={"grant_type": "refresh_token"},
        headers={"apikey": settings.anon_key},
        json={"refresh_token": refresh_token},
        timeout=30,
    )
    response.raise_for_status()
    return cast(Row, response.json())

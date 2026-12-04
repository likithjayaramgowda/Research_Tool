"""Daily keep-alive (R12): stop the free Supabase project pausing after 7 idle days.

Vercel's cron calls GET /api/v1/cron/keep-alive once a day. The endpoint runs one trivial
query against Postgres through the public REST API, with the PUBLIC anon key: it reads one id
from `eval_runs`, the only table `anon` may read (the public eval page, R14). No new privilege
is needed, and the API still never holds the service-role key (D22).

The only secret here is CRON_SECRET. Vercel sends it as `Authorization: Bearer <CRON_SECRET>`
on every cron call, so nobody else can make the API hit the database on our behalf. If it is
unset, every call is refused (fail closed).

Two log lines make it visible in Vercel Logs: one INFO line when the read works, one WARNING
when the secret check fails. Neither ever contains the Authorization header or the secret.

This is pause prevention only. The 30-day clean-up and other guardrails arrive in slice 2.7.
"""

from __future__ import annotations

import hmac
import logging
import sys
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

# The web app's own public settings, read here too so there is one copy of each in Vercel.
URL_ENV = "NEXT_PUBLIC_SUPABASE_URL"
ANON_KEY_ENV = "NEXT_PUBLIC_SUPABASE_ANON_KEY"
CRON_SECRET_ENV = "CRON_SECRET"

TIMEOUT_SECONDS = 10.0


def ensure_info_is_emitted(target: logging.Logger) -> None:
    """Make `target`'s INFO lines come out, wherever the app runs.

    Python drops INFO records unless something configures logging. Vercel's runtime puts a
    handler on the root logger before importing the app, so there we only set the level. Local
    uvicorn configures no root handler, so there we add one that writes to stdout.
    """
    target.setLevel(logging.INFO)
    if not target.hasHandlers():
        target.addHandler(logging.StreamHandler(sys.stdout))


log = logging.getLogger("litlens.keep_alive")
ensure_info_is_emitted(log)


@dataclass(frozen=True)
class SupabaseTarget:
    """Where the hosted project is, and the public key to reach it with."""

    url: str
    anon_key: str


def is_authorized(authorization: str | None, cron_secret: str | None) -> bool:
    """True only if the header is exactly `Bearer <cron_secret>` and a secret is set.

    `hmac.compare_digest` takes the same time however many characters match, so the secret
    cannot be guessed one character at a time by timing the responses.
    """
    if not cron_secret or authorization is None:
        return False
    return hmac.compare_digest(authorization.encode(), f"Bearer {cron_secret}".encode())


def load_target(environ: Mapping[str, str]) -> SupabaseTarget | None:
    """The Supabase URL and anon key from the environment, or None if either is missing."""
    url = environ.get(URL_ENV, "").strip()
    anon_key = environ.get(ANON_KEY_ENV, "").strip()
    if not url or not anon_key:
        return None
    return SupabaseTarget(url=url.rstrip("/"), anon_key=anon_key)


def keep_alive_request(target: SupabaseTarget) -> urllib.request.Request:
    """The one trivial query: a single id from eval_runs, which `anon` is allowed to read."""
    return urllib.request.Request(
        f"{target.url}/rest/v1/eval_runs?select=id&limit=1",
        headers={"apikey": target.anon_key, "Accept": "application/json"},
        method="GET",
    )


def _send(request: urllib.request.Request) -> int:
    """Send the request and return the HTTP status, including error statuses."""
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return int(response.status)
    except urllib.error.HTTPError as error:
        return int(error.code)


Sender = Callable[[urllib.request.Request], int]


def ping_database(target: SupabaseTarget, send: Sender = _send) -> int | None:
    """Run the keep-alive query. Returns the HTTP status, or None if Supabase was unreachable."""
    try:
        return send(keep_alive_request(target))
    except (urllib.error.URLError, TimeoutError, OSError):
        return None

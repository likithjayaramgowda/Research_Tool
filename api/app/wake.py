"""Poke the worker when a paper is ready for it, so processing starts at once (ADR 0015).

The poke carries nothing: no paper id, no user, no Supabase key. All the token can do is ask the
worker to look at its queue. If the settings are missing, or the call fails, the upload still
succeeds and the worker's thirty-minute backstop picks the job up.
"""

from __future__ import annotations

import http.client
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Literal
from urllib.parse import urlsplit

#: The worker's wake URL, and the Modal proxy-auth token pair that opens it.
URL_ENV = "WORKER_WAKE_URL"
KEY_ENV = "WORKER_WAKE_KEY"
SECRET_ENV = "WORKER_WAKE_SECRET"
#: The student's upload waits this long at most.
TIMEOUT_SECONDS = 5.0

log = logging.getLogger("litlens.wake")


@dataclass(frozen=True)
class WakeTarget:
    host: str
    path: str
    key: str
    secret: str


def load_target(environ: Mapping[str, str]) -> WakeTarget | None:
    """Where to poke, or None unless all three settings are present and the URL is HTTPS."""
    url, key, secret = (environ.get(name, "").strip() for name in (URL_ENV, KEY_ENV, SECRET_ENV))
    if not (url and key and secret):
        return None
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.netloc:
        return None
    return WakeTarget(parts.netloc, parts.path or "/", key, secret)


def post(target: WakeTarget) -> int:
    connection = http.client.HTTPSConnection(target.host, timeout=TIMEOUT_SECONDS)
    try:
        connection.request(
            "POST",
            target.path,
            headers={"Modal-Key": target.key, "Modal-Secret": target.secret, "Content-Length": "0"},
        )
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


#: Statuses that mean the platform refused to run work, not that the call was wrong. Modal does
#: not document what it answers once the monthly credit is spent (searched 2026-12-06), so this is
#: a best guess at the usual codes: 402 payment required, 429 limit reached. Unverified.
PAUSED_STATUSES = frozenset({402, 429})

Poked = Literal["woken", "paused", "failed"]


def start_cleanup(environ: Mapping[str, str], send: Callable[[WakeTarget], int] = post) -> Poked:
    """Ask the worker to run the daily clean-up (D9): the same endpoint, marked `daily`.

    The API cannot delete anyone's papers itself: it holds no service-role key (D22). All it can
    do is ask. What gets deleted is decided by the database and the worker, not by this call.
    """

    return _poke_job(environ, "daily", send)


def start_deletion(environ: Mapping[str, str], send: Callable[[WakeTarget], int] = post) -> Poked:
    """Ask the worker to finish the account deletions that were requested (slice 4.4).

    It carries no user: the database holds who asked, and only they could have written it there.
    """
    return _poke_job(environ, "delete", send)


def _poke_job(environ: Mapping[str, str], job: str, send: Callable[[WakeTarget], int]) -> Poked:
    def marked(target: WakeTarget) -> int:
        return send(replace(target, path=f"{target.path}?{job}=true"))

    return poke(environ, marked)


def poke(environ: Mapping[str, str], send: Callable[[WakeTarget], int] = post) -> Poked:
    """How the call went. Never raises; never logs a setting's value.

    "paused" means the worker's host refused to run work (the credit is spent); "failed" is
    anything else that went wrong, which the backstop covers.
    """
    target = load_target(environ)
    if target is None:
        return "failed"
    try:
        status = send(target)
    except (OSError, http.client.HTTPException) as error:
        log.warning("wake failed (%s); the backstop will pick the job up", type(error).__name__)
        return "failed"
    if status in PAUSED_STATUSES:
        log.warning("wake answered %d; the worker's allowance may be spent", status)
        return "paused"
    if not 200 <= status < 300:
        log.warning("wake answered %d; the backstop will pick the job up", status)
        return "failed"
    log.info("wake answered %d; the worker was started", status)
    return "woken"

"""Poke the worker when a paper is ready for it, so processing starts at once (ADR 0015).

The poke carries nothing: no paper id, no user, no Supabase key. All the token can do is ask the
worker to look at its queue. If the settings are missing, or the call fails, the upload still
succeeds and the worker's ten-minute backstop picks the job up.
"""

from __future__ import annotations

import http.client
import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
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


def poke(environ: Mapping[str, str], send: Callable[[WakeTarget], int] = post) -> bool:
    """True if the worker took the call. Never raises; never logs a setting's value."""
    target = load_target(environ)
    if target is None:
        return False
    try:
        status = send(target)
    except (OSError, http.client.HTTPException) as error:
        log.warning("wake failed (%s); the backstop will pick the job up", type(error).__name__)
        return False
    if not 200 <= status < 300:
        log.warning("wake answered %d; the backstop will pick the job up", status)
        return False
    return True

"""Turning a student's question into a vector, with the `embed` Edge Function (ADR 0019).

The function is called with the CALLER'S OWN access token, never a secret key. It checks the
token, charges one embedding to that session (40 a day signed in, 10 anonymous) and runs the same
gte-small model that embedded the chunks, so question and passages live in one vector space.

Errors are told apart only as far as the student's next step differs: a spent allowance, a token
the function refused, or "could not do it right now".
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Protocol, cast

import httpx2

log = logging.getLogger("litlens.embedding")

#: gte-small's output size. A different length means a different model answered.
DIMENSIONS = 384
#: A cold Edge Function loads the model before it answers, which takes a few seconds.
TIMEOUT = httpx2.Timeout(20.0, connect=5.0)


class EmbedError(Exception):
    """The question could not be embedded. `kind` says what the student's next step is."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind


class Embedder(Protocol):
    def embed(self, token: str, text: str) -> list[float]:
        """The question's vector, charged to the session that owns `token`."""
        ...


_shared: httpx2.Client | None = None


def shared_client() -> httpx2.Client:
    """One client per process, so the TLS connection to Supabase is reused between questions."""
    global _shared
    if _shared is None or _shared.is_closed:
        _shared = httpx2.Client(timeout=TIMEOUT, limits=httpx2.Limits(max_keepalive_connections=2))
    return _shared


class EdgeEmbedder:
    def __init__(self, supabase_url: str, anon_key: str, http: httpx2.Client | None = None) -> None:
        self._url = f"{supabase_url.rstrip('/')}/functions/v1/embed"
        self._anon_key = anon_key
        self._http = http

    def embed(self, token: str, text: str) -> list[float]:
        http = self._http or shared_client()
        try:
            response = http.post(
                self._url,
                headers={"apikey": self._anon_key, "Authorization": f"Bearer {token}"},
                json={"input": [text]},
            )
        except httpx2.HTTPError as error:
            log.warning("embed unreachable: %s", type(error).__name__)
            raise EmbedError("unavailable") from error
        if response.status_code == 429:
            raise EmbedError("spent")
        if response.status_code in (401, 403):
            raise EmbedError("refused")
        if response.status_code != 200:
            log.warning("embed answered %d", response.status_code)
            raise EmbedError("unavailable")
        return vector_from(response)


def vector_from(response: httpx2.Response) -> list[float]:
    """The one 384-number vector in the function's answer; anything else is "unavailable"."""
    try:
        body = cast(Mapping[str, object], response.json())
        embeddings = cast(list[list[object]], body["embeddings"])
        vector = [float(cast(float, v)) for v in embeddings[0]]
    except (ValueError, KeyError, IndexError, TypeError) as error:
        raise EmbedError("unavailable") from error
    if len(vector) != DIMENSIONS or len(embeddings) != 1:
        log.warning("embed answered with %d numbers", len(vector))
        raise EmbedError("unavailable")
    return vector

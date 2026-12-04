"""Vectors from the `embed` Edge Function (built-in gte-small, the only embedder).

Each request to the function has 2 s of CPU on the free tier. Measured on the local edge runtime
(2026-12-04): 4 texts of about 350 tokens answer in 0.7 s; 8 hit the limit (HTTP 546 or 503).
So texts go 4 at a time, and a request that hits the limit is split in two and tried again.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, cast

import httpx2

BATCH_SIZE = 4
DIMENSIONS = 384
#: Tries for a single text that keeps failing, with a growing pause between them.
TRIES = 4
#: 546 is Supabase's "worker limit" (CPU or memory); the rest are a busy or restarting runtime.
_TRY_AGAIN = frozenset({429, 500, 502, 503, 504, 546})


class EmbeddingError(Exception):
    pass


class Embedder(Protocol):
    def embed(
        self, texts: Sequence[str], on_progress: Callable[[float], None]
    ) -> tuple[str, list[list[float]]]:
        """The model's name and one vector per text, in order."""
        ...


@dataclass
class EdgeEmbedder:
    http: httpx2.Client
    batch_size: int = BATCH_SIZE
    sleep: Callable[[float], None] = time.sleep
    #: (texts in the request, seconds, HTTP status) for each request, for the logs.
    requests: list[tuple[int, float, int]] = field(default_factory=list[tuple[int, float, int]])

    def embed(
        self, texts: Sequence[str], on_progress: Callable[[float], None]
    ) -> tuple[str, list[list[float]]]:
        model = ""
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            model, batch = self._batch(list(texts[start : start + self.batch_size]))
            vectors.extend(batch)
            on_progress(len(vectors) / len(texts))
        return model, vectors

    def _batch(self, texts: list[str]) -> tuple[str, list[list[float]]]:
        status = 0
        for attempt in range(TRIES):
            started = time.perf_counter()
            try:
                response = self.http.post("/functions/v1/embed", json={"input": texts})
                status = response.status_code
            except httpx2.HTTPError as error:
                status, response = 0, None
                if attempt == TRIES - 1:
                    raise EmbeddingError(type(error).__name__) from error
            self.requests.append((len(texts), time.perf_counter() - started, status))
            if response is not None and status == 200:
                return _read(response.json(), len(texts))
            if status and status not in _TRY_AGAIN:
                break
            if len(texts) > 1:
                middle = len(texts) // 2
                model, first = self._batch(texts[:middle])
                _, second = self._batch(texts[middle:])
                return model, first + second
            self.sleep(2.0**attempt)
        raise EmbeddingError(f"embed answered {status}")


def _read(body: object, expected: int) -> tuple[str, list[list[float]]]:
    """The reply, checked: a wrong count or size would silently misalign text and vectors."""
    reply = cast(dict[str, Any], body) if isinstance(body, dict) else {}
    model, vectors = reply.get("model"), reply.get("embeddings")
    if not isinstance(model, str) or not isinstance(vectors, list):
        raise EmbeddingError("embed sent something else than embeddings")
    found = cast(list[Any], vectors)
    if len(found) != expected or any(
        not isinstance(v, list) or len(cast(list[Any], v)) != DIMENSIONS for v in found
    ):
        raise EmbeddingError(f"embed sent {len(found)} vectors, or ones of the wrong size")
    return model, cast(list[list[float]], found)

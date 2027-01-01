"""FastAPI entrypoint. Every route lives under /api/v1."""

import os
import time
from collections.abc import Mapping
from typing import Annotated

from fastapi import APIRouter, FastAPI, Header, HTTPException

from app import account, cards, gaps, keep_alive, questions, relevance, uploads, wake

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by uptime monitors and CI smoke tests."""
    return {"status": "ok"}


@router.get("/cron/keep-alive")
def cron_keep_alive(
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Daily cron (R12): one trivial query so the free Supabase project never pauses, then ask
    the worker to run the clean-up (D9).

    Each failure gets its own plain status, so the Vercel cron log says what went wrong:
    401 not Vercel's cron, 503 Supabase settings missing, 502 the database did not answer.
    """
    if not keep_alive.is_authorized(authorization, os.environ.get(keep_alive.CRON_SECRET_ENV)):
        # A fixed message on purpose: nothing from the request or the environment goes in it.
        keep_alive.log.warning("keep-alive refused: secret check failed")
        raise HTTPException(status_code=401, detail="Not authorized.")
    target = keep_alive.load_target(os.environ)
    if target is None:
        raise HTTPException(status_code=503, detail="Keep-alive is not configured.")
    started = time.perf_counter()
    status = keep_alive.ping_database(target)
    elapsed_ms = round((time.perf_counter() - started) * 1000)
    if status is None:
        raise HTTPException(status_code=502, detail="Supabase could not be reached.")
    if not 200 <= status < 300:
        raise HTTPException(status_code=502, detail=f"Supabase answered with status {status}.")
    keep_alive.log.info("keep-alive ok: eval_runs read took %d ms", elapsed_ms)
    # The same daily call starts the clean-up (D9), which runs in the worker.
    cleanup = "started" if wake.start_cleanup(os.environ) == "woken" else "not started"
    keep_alive.log.info("daily clean-up %s", cleanup)
    return {"status": "ok", "cleanup": cleanup}


router.include_router(account.router)
router.include_router(uploads.router)
router.include_router(questions.router)
router.include_router(cards.router)
router.include_router(relevance.router)
router.include_router(gaps.router)


DOCS_ENV = "LITLENS_API_DOCS"


def docs_enabled(environ: Mapping[str, str]) -> bool:
    """True only when LITLENS_API_DOCS is exactly "1".

    FastAPI serves interactive docs and the full OpenAPI schema by default, which on a public
    API is a free map of every route. So they are opt-in, and anything else (unset, empty, "0",
    "false", a typo) leaves them off: the setting fails closed.
    """
    return environ.get(DOCS_ENV) == "1"


def create_app(environ: Mapping[str, str]) -> FastAPI:
    """The app, with its docs under /api only if the environment opts in.

    Under /api because that is the only part of the site Vercel routes to this service (D26);
    FastAPI's default /docs would never be reachable there anyway. When off, FastAPI registers
    no docs routes at all, so those paths are plain 404s.
    """
    docs = docs_enabled(environ)
    created = FastAPI(
        title="LitLens API",
        version="0.1.0",
        docs_url="/api/docs" if docs else None,
        redoc_url="/api/redoc" if docs else None,
        openapi_url="/api/openapi.json" if docs else None,
    )
    created.include_router(router)
    return created


app = create_app(os.environ)

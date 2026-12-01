"""FastAPI entrypoint. Every route lives under /api/v1."""

import os
from typing import Annotated

from fastapi import APIRouter, FastAPI, Header, HTTPException

from app import keep_alive

router = APIRouter(prefix="/api/v1")


@router.get("/health")
def health() -> dict[str, str]:
    """Liveness check used by uptime monitors and CI smoke tests."""
    return {"status": "ok"}


@router.get("/cron/keep-alive")
def cron_keep_alive(
    authorization: Annotated[str | None, Header()] = None,
) -> dict[str, str]:
    """Daily cron (R12): one trivial query so the free Supabase project never pauses.

    Each failure gets its own plain status, so the Vercel cron log says what went wrong:
    401 not Vercel's cron, 503 Supabase settings missing, 502 the database did not answer.
    """
    if not keep_alive.is_authorized(authorization, os.environ.get(keep_alive.CRON_SECRET_ENV)):
        raise HTTPException(status_code=401, detail="Not authorized.")
    target = keep_alive.load_target(os.environ)
    if target is None:
        raise HTTPException(status_code=503, detail="Keep-alive is not configured.")
    status = keep_alive.ping_database(target)
    if status is None:
        raise HTTPException(status_code=502, detail="Supabase could not be reached.")
    if not 200 <= status < 300:
        raise HTTPException(status_code=502, detail=f"Supabase answered with status {status}.")
    return {"status": "ok"}


app = FastAPI(title="LitLens API", version="0.1.0")
app.include_router(router)

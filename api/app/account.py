"""Delete my account (R14, slice 4.4).

The API cannot delete an account: it holds no service-role key (D22). It records the request with
the caller's own token, which can only ever name the caller, then pokes the worker, which does the
deleting (worker/litlens_worker/deletion.py). If the poke is lost, the worker's backstop finds the
request within thirty minutes. The database also refuses a caller who has not signed in within the
last 15 minutes.
"""

from __future__ import annotations

import os

from fastapi import APIRouter
from pydantic import BaseModel

from app import wake
from app.errors import api_error
from app.session import CurrentUser, SignedIn
from app.supabase import SignInAgainError, SupabaseError

router = APIRouter()

#: What the student types. The web app asks for the same words (lib/account/delete.ts).
CONFIRMATION = "delete my account"


class DeletionRequest(BaseModel):
    confirm: str


class DeletionRequested(BaseModel):
    #: False if the worker could not be started now: it will pick the request up later.
    started: bool


def request_deletion(caller: SignedIn, request: DeletionRequest) -> DeletionRequested:
    # Checked here too, so that a stray call to this endpoint deletes nothing.
    if request.confirm.strip().lower() != CONFIRMATION:
        raise api_error("confirmation_needed")
    caller.db.request_account_deletion()
    return DeletionRequested(started=wake.start_deletion(os.environ) == "woken")


@router.post("/account/delete", status_code=202)
def delete_account(request: DeletionRequest, caller: CurrentUser) -> DeletionRequested:
    """Ask for the caller's account and all its data to be deleted."""
    try:
        return request_deletion(caller, request)
    except SignInAgainError as error:
        raise api_error("sign_in_again") from error
    except SupabaseError as error:
        raise api_error("supabase_unavailable") from error

"""Recording what a model call cost, per user per day (open item 5)."""

from __future__ import annotations

import logging

from app.supabase import SupabaseError, UserSupabase
from litlens_core.llm import Usage

log = logging.getLogger("litlens.usage")


def record_tokens(db: UserSupabase, usage: Usage) -> bool:
    """Add a call's tokens to the caller's day. True if both counts were written.

    Never raises: the answer has already been given, and a failed tally must not turn a good
    answer into an error. A failure is logged (status only) so a gap in the numbers is visible.
    Zero counts are skipped: the database refuses amounts below 1.
    """
    ok = True
    for kind, amount in (
        ("input_tokens", usage.input_tokens),
        ("output_tokens", usage.output_tokens),
    ):
        if amount <= 0:
            continue
        # One call can never exceed the database's cap of 50,000; a bigger count is written in
        # pieces rather than lost.
        remaining = amount
        while remaining > 0:
            piece = min(remaining, MAX_PER_CALL)
            try:
                reply = db.record_usage(kind, piece)
            except SupabaseError:
                log.warning("token tally failed: %s unreachable", kind)
                return False
            if reply.status != 200:
                log.warning("token tally failed: %s answered %d", kind, reply.status)
                ok = False
                break
            remaining -= piece
    return ok


#: Must match the cap inside record_usage.
MAX_PER_CALL = 50_000

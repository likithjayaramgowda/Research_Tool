"""D22, D24, D25: record_usage, the one privileged write path the API may use with a user's JWT.

It counts an event against the caller (and only the caller) and the global daily ceiling, marks a
signed-in caller active, and returns what is left of today's allowance. The 'activity' kind only
marks the caller active.

The global ceiling itself (eleven users, Gap Check weight, nothing charged on refusal) is proven
in supabase/tests/database/usage_quota.test.sql, where eleven users cost no sign-ups. Test
databases run with a ceiling this suite never reaches (see supabase/seed.sql).

The seeded users A and B keep their counters between runs on the same day, so these tests sign
up two fresh users (alice, bob) and one fresh anonymous visitor per run. They are shared across
the module to stay well inside Supabase Auth's rate limits (sign-ups: 30 per 5 minutes per IP;
anonymous sign-ins: 30 per hour), so each assertion is made relative to the counter just before
the call rather than assuming it starts at zero.
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

import ids
import pytest
from supa import Session, Settings

# Must match private.daily_allowance (D24a).
QUESTIONS = 10
ANON_QUESTIONS = 3
GAP_CHECKS = 1
PAPER_CARDS = 10
RELEVANCE = 10
GAPS = 12

SPENT = (429, "allowance_spent")


@pytest.fixture(scope="module")
def alice(make_user: Callable[[], Session]) -> Session:
    return make_user()


@pytest.fixture(scope="module")
def bob(make_user: Callable[[], Session]) -> Session:
    return make_user()


@pytest.fixture(scope="module")
def visitor(make_anon: Callable[[], Session]) -> Session:
    return make_anon()


def _today() -> str:
    return datetime.now(UTC).date().isoformat()


def _record(session: Session, kind: str = "question", **extra: Any) -> tuple[int, Any]:
    result = session.rpc("record_usage", {"kind": kind, **extra})
    return result.status, result.value if result.status == 200 else result.code


def _used(session: Session, column: str = "questions") -> int:
    """How many of `column` the session has used today (0 if no row yet)."""
    rows = session.select("usage_daily", {"user_id": session.user_id, "day": _today()}).rows
    return int(rows[0][column]) if rows else 0


def _last_active(session: Session) -> datetime:
    (profile,) = session.select("profiles", {"id": session.user_id}).rows
    return datetime.fromisoformat(profile["last_active_at"])


# ── metering ───────────────────────────────────────────────────────────────────────────────
def test_signed_in_user_is_metered_and_told_what_is_left(alice: Session) -> None:
    for _ in range(2):
        before = _used(alice)
        assert _record(alice) == (200, QUESTIONS - (before + 1))
        assert _used(alice) == before + 1


def test_allowance_runs_out_and_stops_counting(alice: Session) -> None:
    # Only this test spends alice's gap checks, so they start at zero.
    assert [_record(alice, "gap_check") for _ in range(GAP_CHECKS)] == [(200, 0)]
    assert _record(alice, "gap_check") == SPENT
    assert _used(alice, "gap_checks") == GAP_CHECKS  # the refused call counted nothing


def test_anonymous_session_is_metered_and_gets_its_allowance_back(visitor: Session) -> None:
    remaining = [_record(visitor) for _ in range(ANON_QUESTIONS)]
    assert remaining == [(200, n) for n in range(ANON_QUESTIONS - 1, -1, -1)]
    assert _record(visitor) == SPENT


def test_anonymous_session_reads_its_own_usage_row(visitor: Session) -> None:
    """D25: so the UI can show what is left. Only its own row."""
    rows = visitor.select("usage_daily").rows
    assert [(row["user_id"], row["day"]) for row in rows] == [(visitor.user_id, _today())]


def test_anonymous_session_still_cannot_write_its_usage_row(visitor: Session) -> None:
    key = {"user_id": visitor.user_id, "day": _today()}
    before = visitor.select("usage_daily", key).rows
    inserted = visitor.insert("usage_daily", {"user_id": visitor.user_id, "day": "2026-04-04"})
    assert (inserted.status, inserted.code) == (403, "42501")
    assert visitor.update("usage_daily", key, {"questions": 0}).affected == 0
    assert visitor.delete("usage_daily", key).affected == 0
    assert visitor.select("usage_daily", key).rows == before


def test_each_anonymous_session_has_its_own_meter(visitor: Session, anon: Session) -> None:
    """`anon` is a different fresh anonymous session; only this test spends its questions."""
    # Use the visitor up, whatever ran first. Bounded, so a missing cap fails instead of hanging.
    for _ in range(ANON_QUESTIONS):
        _record(visitor)
    assert _record(visitor) == SPENT
    assert _record(anon) == (200, ANON_QUESTIONS - 1)


def test_anonymous_session_has_no_gap_check_allowance(anon: Session) -> None:
    assert _record(anon, "gap_check") == SPENT


def test_paper_cards_run_out_and_the_refused_one_counts_nothing(
    make_user: Callable[[], Session],
) -> None:
    """D43: ten a day, then the same refusal as a spent question allowance."""
    maker = make_user()
    assert [_record(maker, "paper_card") for _ in range(PAPER_CARDS)] == [
        (200, n) for n in range(PAPER_CARDS - 1, -1, -1)
    ]
    assert _record(maker, "paper_card") == SPENT
    assert _used(maker, "paper_cards") == PAPER_CARDS
    assert _used(maker) == 0  # cards and questions are counted apart


def test_a_demo_session_makes_no_cards(anon: Session) -> None:
    before = _used(anon, "paper_cards")
    assert _record(anon, "paper_card") == SPENT
    assert _used(anon, "paper_cards") == before


def test_simultaneous_card_requests_cannot_overspend(make_user: Callable[[], Session]) -> None:
    """Check-and-count is one statement: 25 requests at once still buy exactly 10 cards."""
    racer = make_user()
    settings = Settings(url=racer.base_url, anon_key=racer.anon_key)
    token = racer.access_token

    def one(_: int) -> tuple[int, Any]:
        session = Session(settings, token)
        try:
            return _record(session, "paper_card")
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=25) as pool:
        results = list(pool.map(one, range(25)))
    assert sum(1 for status, _ in results if status == 200) == PAPER_CARDS
    assert all(r == SPENT for r in results if r[0] != 200)
    assert _used(racer, "paper_cards") == PAPER_CARDS


# ── relevance (10 a day) and gaps (12 a day): slices 3.2 and 3.3 ────────────────────────────
KINDS = [("relevance", RELEVANCE, "relevance_checks"), ("gaps", GAPS, "gap_runs")]


@pytest.mark.parametrize(("kind", "allowance", "column"), KINDS)
def test_each_new_kind_runs_out_and_the_refused_one_counts_nothing(
    kind: str, allowance: int, column: str, make_user: Callable[[], Session]
) -> None:
    maker = make_user()
    assert [_record(maker, kind) for _ in range(allowance)] == [
        (200, n) for n in range(allowance - 1, -1, -1)
    ]
    assert _record(maker, kind) == SPENT
    assert _used(maker, column) == allowance
    assert _used(maker) == 0 and _used(maker, "paper_cards") == 0  # counted apart from the rest


@pytest.mark.parametrize(("kind", "allowance", "column"), KINDS)
def test_a_demo_session_gets_none_of_either(
    kind: str, allowance: int, column: str, anon: Session
) -> None:
    before = _used(anon, column)
    assert _record(anon, kind) == SPENT
    assert _used(anon, column) == before


@pytest.mark.parametrize(("kind", "allowance", "column"), KINDS)
def test_simultaneous_requests_cannot_overspend_either(
    kind: str, allowance: int, column: str, make_user: Callable[[], Session]
) -> None:
    """Check-and-count is one statement: 25 requests at once buy exactly the allowance."""
    racer = make_user()
    settings = Settings(url=racer.base_url, anon_key=racer.anon_key)
    token = racer.access_token

    def one(_: int) -> tuple[int, Any]:
        session = Session(settings, token)
        try:
            return _record(session, kind)
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=25) as pool:
        results = list(pool.map(one, range(25)))
    assert sum(1 for status, _ in results if status == 200) == allowance
    assert all(r == SPENT for r in results if r[0] != 200)
    assert _used(racer, column) == allowance


def test_unknown_kinds_are_refused(alice: Session) -> None:
    before = (_used(alice), _used(alice, "gap_checks"))
    for kind in ["upload", "questions", "", "question; drop table x", "QUESTION"]:
        assert _record(alice, kind) == (400, "22023"), kind
    assert (_used(alice), _used(alice, "gap_checks")) == before


# ── only ever the caller ───────────────────────────────────────────────────────────────────
def test_a_cannot_inflate_b_usage(alice: Session, bob: Session) -> None:
    bob_before = _used(bob)
    for _ in range(3):
        _record(alice)
    assert _used(bob) == bob_before


def test_simultaneous_requests_cannot_overspend(make_user: Callable[[], Session]) -> None:
    """Check-and-count is one statement: 25 requests at once still buy exactly 10 questions."""
    racer = make_user()
    settings = Settings(url=racer.base_url, anon_key=racer.anon_key)
    clients = [Session(settings, racer.access_token) for _ in range(25)]
    try:
        with ThreadPoolExecutor(max_workers=25) as pool:
            results = [status for status, _ in pool.map(_record, clients)]
    finally:
        for client in clients:
            client.close()
    assert sorted(results).count(200) == QUESTIONS
    assert results.count(429) == 25 - QUESTIONS
    assert _used(racer) == QUESTIONS


@pytest.mark.parametrize("argument", ["user_id", "uid", "caller", "profile_id", "id"])
def test_no_argument_can_name_another_user(argument: str, alice: Session, bob: Session) -> None:
    """The function takes `kind` and nothing else, so PostgREST finds no function to call."""
    before = (_used(alice), _used(bob))
    status, _ = _record(alice, **{argument: bob.user_id})
    assert status == 404
    assert (_used(alice), _used(bob)) == before


def test_seeded_users_cannot_reach_each_other_through_the_function(
    user_a: Session, user_b: Session
) -> None:
    before = _used(user_b)
    _record(user_a)  # may already be at its allowance from earlier runs today; either way:
    assert _used(user_b) == before


# ── last_active_at ─────────────────────────────────────────────────────────────────────────
def test_call_marks_a_signed_in_user_active(bob: Session) -> None:
    before = _last_active(bob)
    assert _record(bob)[0] == 200
    after = _last_active(bob)
    assert after > before
    assert after < datetime.now(UTC) + timedelta(minutes=1)  # the database's now, not later


def test_user_cannot_set_last_active_at_directly(bob: Session) -> None:
    before = _last_active(bob)
    result = bob.update("profiles", {"id": bob.user_id}, {"last_active_at": "2099-01-01T00:00Z"})
    assert (result.status, result.code) == (403, "42501")
    assert _last_active(bob) == before


def test_user_cannot_set_last_active_at_through_the_function(bob: Session) -> None:
    status, _ = _record(bob, last_active_at="2099-01-01T00:00:00Z")
    assert status == 404  # no such parameter exists
    assert _last_active(bob) < datetime.now(UTC) + timedelta(minutes=1)


# ── activity (D25) ─────────────────────────────────────────────────────────────────────────
def _summary(allowance: int, used: int) -> dict[str, int]:
    return {"allowance": allowance, "used": used, "remaining": max(allowance - used, 0)}


def test_activity_marks_a_signed_in_user_active(bob: Session) -> None:
    before = _last_active(bob)
    assert _record(bob, "activity")[0] == 200
    after = _last_active(bob)
    assert after > before
    assert after < datetime.now(UTC) + timedelta(minutes=1)


def test_activity_returns_a_signed_in_users_allowance(bob: Session) -> None:
    """The web app reads what's left from here, never from its own copy of the numbers."""
    assert _record(bob, "activity") == (
        200,
        {
            "questions": _summary(QUESTIONS, _used(bob)),
            "gap_checks": _summary(GAP_CHECKS, _used(bob, "gap_checks")),
            "paper_cards": _summary(PAPER_CARDS, _used(bob, "paper_cards")),
            "relevance": _summary(RELEVANCE, _used(bob, "relevance_checks")),
            "gaps": _summary(GAPS, _used(bob, "gap_runs")),
        },
    )


def test_activity_returns_an_anonymous_sessions_allowance(anon: Session) -> None:
    assert _record(anon, "activity") == (
        200,
        {
            "questions": _summary(ANON_QUESTIONS, _used(anon)),
            "gap_checks": _summary(0, 0),
            "paper_cards": _summary(0, 0),
            "relevance": _summary(0, 0),
            "gaps": _summary(0, 0),
        },
    )


def test_activity_follows_usage_as_it_happens(make_user: Callable[[], Session]) -> None:
    fresh = make_user()
    assert _record(fresh, "activity")[1]["questions"] == _summary(QUESTIONS, 0)
    _record(fresh)
    _record(fresh, "gap_check")
    _record(fresh, "paper_card")
    _record(fresh, "relevance")
    _record(fresh, "gaps")
    assert _record(fresh, "activity")[1] == {
        "questions": _summary(QUESTIONS, 1),
        "gap_checks": _summary(GAP_CHECKS, 1),
        "paper_cards": _summary(PAPER_CARDS, 1),
        "relevance": _summary(RELEVANCE, 1),
        "gaps": _summary(GAPS, 1),
    }


def test_activity_counts_nothing_and_spends_nothing(bob: Session) -> None:
    before = (_used(bob), _used(bob, "gap_checks"))
    for _ in range(QUESTIONS + 1):  # more pings than the whole question allowance
        assert _record(bob, "activity")[0] == 200
    assert (_used(bob), _used(bob, "gap_checks")) == before
    assert _record(bob) == (200, QUESTIONS - (before[0] + 1))  # the allowance is untouched


def test_anonymous_activity_records_the_visit_and_spends_nothing(
    make_anon: Callable[[], Session],
) -> None:
    """Slice 2.7: today's row, all zeros, is how the clean-up knows a demo session is in use."""
    fresh = make_anon()
    for _ in range(2):
        assert _record(fresh, "activity")[0] == 200
    (row,) = fresh.select("usage_daily").rows
    assert (row["day"], row["questions"], row["gap_checks"], row["embeddings"]) == (
        _today(),
        0,
        0,
        0,
    )


# ── who may call it ────────────────────────────────────────────────────────────────────────
def test_callable_with_a_user_jwt(bob: Session) -> None:
    before = _used(bob)
    assert _record(bob) == (200, QUESTIONS - (before + 1))


@pytest.mark.parametrize("kind", ["question", "activity"])
def test_not_callable_without_a_session(kind: str, nobody: Session) -> None:
    assert _record(nobody, kind) == (401, "42501")


def test_refusals_carry_a_stable_code_and_placeholder_copy(visitor: Session) -> None:
    """The UI tells the two refusals apart by `code`; the wording is Likith's (TODO(copy)).

    ceiling_reached travels the same path (pgTAP proves the function raises it); this checks the
    shape PostgREST gives a refusal over HTTP."""
    response = visitor.raw_rpc("record_usage", {"kind": "question"})
    assert response.status_code == 429
    assert response.json()["code"] == "allowance_spent"
    assert response.json()["message"] == "TODO(copy)"


def test_fresh_users_are_not_the_seeded_ones(alice: Session, bob: Session) -> None:
    """Guards the tests above: alice and bob are genuinely new and distinct."""
    assert len({alice.user_id, bob.user_id, ids.A_USER, ids.B_USER}) == 4


# ── how much (slice 2.2): token accounting and embeddings ──────────────────────────────────
def test_tokens_are_added_to_the_callers_own_row_over_http(alice: Session, bob: Session) -> None:
    bob_before = (_used(bob, "input_tokens"), _used(bob, "output_tokens"))
    before = _used(alice, "input_tokens")
    assert _record(alice, "input_tokens", amount=700) == (200, before + 700)
    assert _record(alice, "output_tokens", amount=90)[0] == 200
    assert _used(alice, "input_tokens") == before + 700
    assert (_used(bob, "input_tokens"), _used(bob, "output_tokens")) == bob_before


def test_there_is_no_way_to_name_whose_tokens_to_add(alice: Session, bob: Session) -> None:
    """The function has no user argument: an extra one is an unknown parameter, not a target."""
    before = _used(bob, "input_tokens")
    result = alice.rpc(
        "record_usage", {"kind": "input_tokens", "amount": 5, "user_id": bob.user_id}
    )
    assert result.status != 200
    assert _used(bob, "input_tokens") == before


def test_anonymous_sessions_record_tokens_too(visitor: Session) -> None:
    before = _used(visitor, "input_tokens")
    assert _record(visitor, "input_tokens", amount=40) == (200, before + 40)


@pytest.mark.parametrize("amount", [0, -1, 50001])
def test_a_token_amount_outside_the_bounds_is_refused_and_counts_nothing(
    alice: Session, amount: int
) -> None:
    before = _used(alice, "input_tokens")
    status, _ = _record(alice, "input_tokens", amount=amount)
    assert status == 400
    assert _used(alice, "input_tokens") == before


def test_questions_cannot_be_charged_in_bulk(alice: Session) -> None:
    before = _used(alice)
    assert _record(alice, "question", amount=5)[0] == 400
    assert _used(alice) == before


def test_embeddings_are_metered_per_session(anon: Session) -> None:
    """`anon` is fresh and only this test embeds with it: ten a day, then the honest refusal."""
    results = [_record(anon, "embedding") for _ in range(10)]
    assert results == [(200, n) for n in range(9, -1, -1)]
    assert _record(anon, "embedding") == SPENT
    assert _used(anon, "embeddings") == 10

"""An anonymous demo session becoming a real account keeps its identity (slice 0.4, part 3).

A recruiter tries the demo, then signs in. The web app links the Google identity to the SAME
user (supabase.auth.linkIdentity) instead of starting a new session, and the on_auth_user_upgraded
trigger creates the profile when is_anonymous goes true -> false.

The real Google round trip cannot run here (it needs Google's servers and a person). This test
drives the same flip through real Supabase Auth by the other route Auth offers, adding an email
and password to the anonymous user, and checks everything the app relies on. The Google-specific
database statements GoTrue runs on linking are replayed in
supabase/tests/database/upgrade_profile.test.sql.
"""

from __future__ import annotations

import uuid

from supa import (
    Session,
    Settings,
    anonymous_session,
    jwt_claims,
    refresh_session,
    update_user,
)
from test_usage import ANON_QUESTIONS, GAP_CHECKS, QUESTIONS


def test_upgrading_a_demo_session_keeps_the_user_and_creates_a_profile(
    settings: Settings,
) -> None:
    demo = anonymous_session(settings)
    before = Session(settings, demo["access_token"])
    user_id = before.user_id
    assert before.claims["is_anonymous"] is True

    # D21: no profile while anonymous, and the demo's activity ping works without one.
    assert before.select("profiles", {"id": user_id}).rows == []
    ping = before.rpc("record_usage", {"kind": "activity"})
    assert ping.status == 200
    assert ping.value["questions"]["allowance"] == ANON_QUESTIONS
    # One live demo question, metered against auth.users(id) (D21).
    assert before.rpc("record_usage", {"kind": "question"}).status == 200

    # The upgrade, through real Auth: the same user gains a permanent identity.
    email = f"upgrade-{uuid.uuid4().hex[:12]}@litlens.test"
    user = update_user(
        settings,
        demo["access_token"],
        {"email": email, "password": "local-test-password", "data": {"full_name": "Recruiter"}},
    )
    assert user["id"] == user_id
    assert user["is_anonymous"] is False

    # The session carries on: its refresh token is still good and yields a non-anonymous token
    # for the same user. This is what the proxy does when the access token next expires.
    refreshed = refresh_session(settings, demo["refresh_token"])
    after = Session(settings, refreshed["access_token"])
    assert after.user_id == user_id
    assert jwt_claims(refreshed["access_token"])["is_anonymous"] is False

    # The trigger made the profile, and the user can read it.
    profile = after.select("profiles", {"id": user_id})
    assert profile.status == 200
    assert [(row["id"], row["display_name"]) for row in profile.rows] == [(user_id, "Recruiter")]

    # Usage followed the user id across the upgrade: the demo question still counts, now
    # against the signed-in allowance.
    ping = after.rpc("record_usage", {"kind": "activity"})
    assert ping.status == 200
    assert ping.value["questions"] == {
        "allowance": QUESTIONS,
        "used": 1,
        "remaining": QUESTIONS - 1,
    }
    assert ping.value["gap_checks"]["allowance"] == GAP_CHECKS
    # And activity now stamps the new profile (D25).
    stamped = after.select("profiles", {"id": user_id}).rows[0]["last_active_at"]
    assert stamped is not None

    before.close()
    after.close()

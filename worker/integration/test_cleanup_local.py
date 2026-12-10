"""The clean-up against local Supabase: real Auth, real Storage, real database.

Time is shifted by writing old timestamps straight into the local database (through Docker, since
no API can set them), then the clean-up runs for real. It only ever reaches this machine
(`local_target`). It deletes whatever else on the local stack is old enough, which is the point.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from datetime import UTC, datetime

from student import Student
from supa import Settings, jwt_claims, sign_in_anonymously

import pdfs
from litlens_worker.cleanup import CleanupStore, clean_up
from litlens_worker.pipeline import Pipeline
from litlens_worker.store import Row, SupabaseStore

DEMO = "00000000-0000-0000-0000-0000000000de"


def sql(statement: str) -> str:
    return subprocess.run(
        [
            "docker",
            "exec",
            "supabase_db_litlens",
            "psql",
            "-U",
            "postgres",
            "-d",
            "postgres",
            "-v",
            "ON_ERROR_STOP=1",
            "-Atc",
            statement,
        ],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def anonymous(settings: Settings) -> str:
    return str(jwt_claims(sign_in_anonymously(settings))["sub"])


def age(user: str, days: int) -> None:
    sql(
        f"update auth.users set created_at = now() - interval '{days} days', "
        f"last_sign_in_at = now() - interval '{days} days' where id = '{user}'"
    )


def exists(user: str) -> bool:
    return sql(f"select count(*) from auth.users where id = '{user}'") == "1"


def test_old_libraries_and_unused_demo_sessions_go_and_nothing_else_does(
    make_student: Callable[[], Student],
    worker: tuple[SupabaseStore, Pipeline],
    settings: Settings,
) -> None:
    http = worker[0].http
    gone, kept = make_student(), make_student()
    old_paper, new_paper = gone.upload(pdfs.normal()), kept.upload(pdfs.normal())
    old_path = str(gone.paper(old_paper)["storage_path"])
    new_path = str(kept.paper(new_paper)["storage_path"])
    sql(
        "update public.profiles set last_active_at = now() - interval '31 days' "
        f"where id = '{gone.session.user_id}'"
    )
    sql(
        "update public.profiles set last_active_at = now() - interval '29 days' "
        f"where id = '{kept.session.user_id}'"
    )

    for student in (gone, kept):
        sql(
            "insert into public.messages (collection_id, role, content) "
            "select id, 'user', 'a saved question' from public.collections "
            f"where owner_id = '{student.session.user_id}'"
        )

    def saved(student: Student) -> str:
        return sql(
            "select count(*) from public.messages m join public.collections c "
            f"on c.id = m.collection_id where c.owner_id = '{student.session.user_id}'"
        )

    unused, visiting, fresh = anonymous(settings), anonymous(settings), anonymous(settings)
    age(unused, 8)
    age(visiting, 8)
    sql(f"insert into public.usage_daily (user_id, day) values ('{unused}', current_date - 9)")
    sql(f"insert into public.usage_daily (user_id, day) values ('{visiting}', current_date - 1)")

    def demo_papers() -> list[Row]:
        return http.get(f"/rest/v1/papers?collection_id=eq.{DEMO}&select=id").json()

    demo_before = demo_papers()
    store = CleanupStore(http)

    would = clean_up(store, datetime.now(UTC), dry_run=True)
    assert would["papers"] >= 1 and would["anonymous_users"] >= 1
    assert worker[0].paper(old_paper) is not None and worker[0].download(old_path) is not None
    assert exists(unused)

    did = clean_up(store, datetime.now(UTC))
    assert did["papers"] >= 1 and did["failed"] == 0

    # The inactive student's paper and file are gone; the account is not.
    assert worker[0].paper(old_paper) is None
    assert worker[0].download(old_path) is None
    assert exists(gone.session.user_id)
    # So are their saved questions; the other student's stay.
    assert (saved(gone), saved(kept)) == ("0", "1")
    # The other student keeps both.
    assert worker[0].paper(new_paper) is not None
    assert worker[0].download(new_path) is not None
    # The unused demo session went, with its usage rows; the visited and the new one stayed.
    assert not exists(unused)
    assert sql(f"select count(*) from public.usage_daily where user_id = '{unused}'") == "0"
    assert exists(visiting) and exists(fresh)
    assert demo_papers() == demo_before

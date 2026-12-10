"""Slice 2.7 against a real local Supabase: the caps through the real API, what no session can
reach, and the races that only two connections at once can show.

Changing a cap needs the database owner, so these reach the local database through
`docker exec`, like the other race tests, and put every setting back.
"""

from __future__ import annotations

import json
import subprocess
import time
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import cast

import httpx2
import pytest
from fastapi.testclient import TestClient
from supa import Session, Settings, local_db_container

from app.main import app

SUPABASE_DIR = Path(__file__).resolve().parents[2]
PDF = b"%PDF-1.4 a small test paper"
MONTH = "date_trunc('month', now() at time zone 'utc')::date"
COUNTED = f"coalesce((select papers from private.parse_month where month = {MONTH}), 0)"
LIBRARIES = (
    "(select count(distinct c.owner_id) from public.papers p "
    "join public.collections c on c.id = p.collection_id where c.owner_id is not null)"
)


def _psql(settings: Settings) -> list[str]:
    container = local_db_container(SUPABASE_DIR / "config.toml")
    return [
        "docker",
        "exec",
        "-i",
        container,
        "psql",
        "-U",
        "postgres",
        "-X",
        "-q",
        "-At",
        "-v",
        "ON_ERROR_STOP=1",
    ]


def sql(settings: Settings, statements: str) -> str:
    run = subprocess.run(
        _psql(settings), input=statements, capture_output=True, text=True, check=False, timeout=60
    )
    assert run.returncode == 0, run.stderr
    return run.stdout.strip()


@pytest.fixture
def caps(settings: Settings) -> Iterator[Callable[..., None]]:
    """Set the caps for one test; the seeded values come back afterwards."""
    before = sql(
        settings,
        "select monthly_parse_cap, active_library_cap, student_parse_cap "
        "from private.quota_settings",
    ).split("|")

    def set_caps(
        parse: str = "1000000", libraries: str = "1000000", student: str = "1000000"
    ) -> None:
        sql(
            settings,
            f"update private.quota_settings set monthly_parse_cap = {parse}, "
            f"active_library_cap = {libraries}, student_parse_cap = {student}",
        )

    yield set_caps
    set_caps(*before)


@pytest.fixture
def api(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_URL", settings.url)
    monkeypatch.setenv("NEXT_PUBLIC_SUPABASE_ANON_KEY", settings.anon_key)
    monkeypatch.setenv("GROQ_API_KEY", "gsk_not_a_real_key")  # never used: see the question test
    monkeypatch.setattr("app.llm._client", None)
    return TestClient(app)


def auth(session: Session) -> dict[str, str]:
    return {"Authorization": f"Bearer {session.access_token}"}


def intent(api: TestClient, session: Session) -> tuple[int, dict[str, object]]:
    body = {"file_name": "paper.pdf", "size": len(PDF), "content_type": "application/pdf"}
    response = api.post("/api/v1/uploads/intent", json=body, headers=auth(session))
    return response.status_code, response.json()


def code(body: dict[str, object]) -> object:
    return cast(dict[str, object], body["detail"])["code"]


def own_papers(session: Session) -> int:
    return len(
        [
            r
            for r in session.select("papers").rows
            if str(r["storage_path"]).startswith(session.user_id)
        ]
    )


@pytest.fixture(scope="module")
def students(make_user: Callable[[], Session]) -> list[Session]:
    return [make_user(), make_user()]


# ── the caps through the real API ───────────────────────────────────────────────────────────
def test_a_full_month_refuses_the_intent_and_stores_nothing(
    api: TestClient, students: list[Session], settings: Settings, caps: Callable[..., None]
) -> None:
    caps(parse=sql(settings, f"select {COUNTED}"))
    status, body = intent(api, students[0])
    assert (status, code(body)) == (409, "processing_full")
    assert own_papers(students[0]) == 0
    assert students[0].list_folder("papers", students[0].user_id) == (200, [])


def test_a_month_that_fills_mid_upload_refuses_completion_and_removes_the_file(
    api: TestClient, students: list[Session], settings: Settings, caps: Callable[..., None]
) -> None:
    student = students[0]
    status, body = intent(api, student)
    assert status == 201, body
    assert student.put_signed(str(body["upload_url"]), PDF) == 200
    caps(parse=sql(settings, f"select {COUNTED}"))
    done = api.post(f"/api/v1/uploads/{body['paper_id']}/complete", headers=auth(student))
    assert (done.status_code, code(done.json())) == (409, "processing_full")
    assert own_papers(student) == 0
    assert student.list_folder("papers", student.user_id) == (200, [])


def test_a_student_at_their_limit_is_refused_and_others_are_not(
    api: TestClient, make_user: Callable[[], Session], caps: Callable[..., None]
) -> None:
    heavy, other = make_user(), make_user()
    caps(student="1")
    status, body = intent(api, heavy)
    assert status == 201, body
    # A second upload started before the first was counted: it is refused when it completes.
    status, second = intent(api, heavy)
    assert status == 201, second
    for upload, expected in ((body, 200), (second, 409)):
        assert heavy.put_signed(str(upload["upload_url"]), PDF) == 200
        done = api.post(f"/api/v1/uploads/{upload['paper_id']}/complete", headers=auth(heavy))
        assert done.status_code == expected, done.text
    assert code(done.json()) == "student_limit_reached"
    assert own_papers(heavy) == 1  # the refused paper and its file are gone
    stored = heavy.list_folder("papers", heavy.user_id)[1]
    assert len(cast(list[object], stored)) == 1

    status, body = intent(api, heavy)
    assert (status, code(body)) == (409, "student_limit_reached")
    assert intent(api, other)[0] == 201


def test_a_full_site_refuses_a_new_library_but_not_an_existing_one(
    api: TestClient, students: list[Session], settings: Settings, caps: Callable[..., None]
) -> None:
    first, second = students
    status, body = intent(api, first)
    assert status == 201, body
    caps(libraries=sql(settings, f"select {LIBRARIES}"))
    status, body = intent(api, second)
    assert (status, code(body)) == (409, "libraries_full")
    assert own_papers(second) == 0
    assert intent(api, first)[0] == 201


# ── one question at a time ──────────────────────────────────────────────────────────────────
def test_while_a_question_runs_another_is_refused_and_not_charged(
    api: TestClient, make_user: Callable[[], Session]
) -> None:
    student = make_user()
    running = student.raw_rpc("begin_question", {}).json()  # as if a question were in progress
    assert isinstance(running, str)

    def ask() -> tuple[int, object]:
        response = api.post(
            "/api/v1/questions",
            json={"question": "Does it work?", "scope": "library"},
            headers=auth(student),
        )
        return response.status_code, code(response.json())

    assert ask() == (429, "question_in_flight")
    assert student.select("usage_daily").rows == []  # nothing was counted at all

    assert student.raw_rpc("end_question", {"held": running}).json() is True
    # Free again: the next one gets as far as the charge, which is made to refuse it so that no
    # model is ever called. The refusal gives the slot back, so a third is treated the same.
    for _ in range(10):
        student.rpc("record_usage", {"kind": "question"})
    assert ask() == (429, "allowance_spent")
    assert ask() == (429, "allowance_spent")


def test_of_eight_simultaneous_requests_for_the_slot_one_wins(
    make_user: Callable[[], Session],
) -> None:
    student = make_user()

    def take(_: int) -> httpx2.Response:
        return student.raw_rpc("begin_question", {})

    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(take, range(8)))
    assert [r.status_code for r in replies] == [200] * 8
    assert sum(r.json() is not None for r in replies) == 1


# ── what no session can reach ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("who", ["user_a", "anon", "nobody"])
@pytest.mark.parametrize(
    ("function", "args"), [("delete_stale_papers", {"dry_run": True}), ("orphaned_files", {})]
)
def test_no_session_can_run_the_cleanup(
    request: pytest.FixtureRequest, who: str, function: str, args: dict[str, object]
) -> None:
    session: Session = request.getfixturevalue(who)
    response = session.raw_rpc(function, args)
    assert response.status_code in (401, 403)
    assert response.json()["code"] == "42501"


def test_without_a_session_there_is_no_question_slot(nobody: Session) -> None:
    assert nobody.raw_rpc("begin_question", {}).status_code in (401, 403)


# ── the races ───────────────────────────────────────────────────────────────────────────────
def _as_student(user: str, statement: str) -> str:
    claims = json.dumps({"sub": user, "role": "authenticated", "is_anonymous": False})
    return (
        "begin; set local role authenticated; "
        f"select set_config('request.jwt.claims', '{claims}', true); {statement};"
    )


def race(settings: Settings, first: str, second: str) -> tuple[bool, str]:
    """Run `first` in a transaction that stays open for two seconds, and `second` meanwhile.

    Returns whether `second` succeeded, and what it said. Without a lock it cannot see what
    `first` has not committed, so it slips through; this is true every time, not now and then.
    """
    holder = subprocess.Popen(
        _psql(settings),
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert holder.stdin
    holder.stdin.write(f"{first} select pg_sleep(2); commit;\n")
    holder.stdin.close()
    time.sleep(0.8)
    other = subprocess.run(
        _psql(settings), input=f"{second} commit;", capture_output=True, text=True, timeout=60
    )
    assert holder.wait(timeout=60) == 0, holder.stderr and holder.stderr.read()
    return other.returncode == 0, other.stderr


@pytest.fixture
def racers(settings: Settings) -> Iterator[list[tuple[str, str]]]:
    """Two students made straight in the database (user id, library id), removed afterwards."""
    made = [(str(uuid.uuid4()), str(uuid.uuid4())) for _ in range(2)]
    for user, library in made:
        sql(
            settings,
            f"insert into auth.users (id, is_anonymous) values ('{user}', false); "
            f"insert into public.collections (id, owner_id, name) "
            f"values ('{library}', '{user}', 'Race');",
        )
    yield made
    users = ",".join(f"'{user}'" for user, _ in made)
    prefixes = " or ".join(f"name like '{user}/%'" for user, _ in made)
    sql(
        settings,
        f"set storage.allow_delete_query = 'true'; delete from storage.objects where {prefixes}; "
        f"delete from auth.users where id in ({users});",
    )


def new_paper(user: str, library: str, paper: str) -> str:
    return (
        "insert into public.papers (id, collection_id, storage_path, original_filename, "
        f"file_size_bytes, status) values ('{paper}', '{library}', '{user}/{paper}.pdf', "
        "'r.pdf', 10, 'uploading')"
    )


def test_two_new_libraries_cannot_both_take_the_last_place(
    settings: Settings, caps: Callable[..., None], racers: list[tuple[str, str]]
) -> None:
    caps(libraries=sql(settings, f"select {LIBRARIES} + 1"))
    first, second = (
        _as_student(user, new_paper(user, library, str(uuid.uuid4()))) for user, library in racers
    )
    succeeded, said = race(settings, first, second)
    assert not succeeded and "libraries_full" in said


def test_two_uploads_cannot_both_take_the_months_last_place(
    settings: Settings, caps: Callable[..., None], racers: list[tuple[str, str]]
) -> None:
    caps()
    statements: list[str] = []
    for user, library in racers:
        paper = str(uuid.uuid4())
        sql(
            settings,
            f"{new_paper(user, library, paper)}; insert into storage.objects (bucket_id, name, "
            f"metadata) values ('papers', '{user}/{paper}.pdf', '{{\"size\": 10}}');",
        )
        statements.append(
            _as_student(user, f"update public.papers set status = 'uploaded' where id = '{paper}'")
        )
    caps(parse=sql(settings, f"select {COUNTED} + 1"))
    before = int(sql(settings, f"select {COUNTED}"))
    succeeded, said = race(settings, statements[0], statements[1])
    assert not succeeded and "processing_full" in said
    assert int(sql(settings, f"select {COUNTED}")) == before + 1


def test_one_students_two_uploads_cannot_both_take_their_last_place(
    settings: Settings, caps: Callable[..., None], racers: list[tuple[str, str]]
) -> None:
    caps()
    user, library = racers[0]
    statements: list[str] = []
    for _ in range(2):
        paper = str(uuid.uuid4())
        sql(
            settings,
            f"{new_paper(user, library, paper)}; insert into storage.objects (bucket_id, name, "
            f"metadata) values ('papers', '{user}/{paper}.pdf', '{{\"size\": 10}}');",
        )
        statements.append(
            _as_student(user, f"update public.papers set status = 'uploaded' where id = '{paper}'")
        )
    caps(student="1")
    succeeded, said = race(settings, statements[0], statements[1])
    assert not succeeded and "student_limit_reached" in said
    counted = f"select papers from private.parse_student_month where user_id = '{user}'"
    assert sql(settings, counted) == "1"

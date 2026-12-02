"""Tests for the helpers in supa.py, including the service-role guard. No network needed."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
from pathlib import Path

import httpx2
import pytest
from supa import (
    NotLocalError,
    Result,
    ServiceRoleKeyPresentError,
    Settings,
    assert_local_target,
    assert_no_service_role,
    db_container_name,
    eq_filters,
    find_service_role_keys,
    is_privileged_key,
    jwt_claims,
    load_settings,
    local_db_container,
    parse_response,
    pgtap_remote_hazards,
    pgtap_sets_extensions_path,
)


def make_jwt(claims: dict[str, object]) -> str:
    def part(data: dict[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'HS256', 'typ': 'JWT'})}.{part(claims)}.signature"


ANON_JWT = make_jwt({"role": "anon", "iss": "supabase-demo"})
SERVICE_JWT = make_jwt({"role": "service_role", "iss": "supabase-demo"})


def test_jwt_claims_reads_the_payload() -> None:
    assert jwt_claims(ANON_JWT)["role"] == "anon"


@pytest.mark.parametrize("token", ["", "a.b", "not-a-jwt", "a.!!!.c"])
def test_jwt_claims_rejects_non_jwts(token: str) -> None:
    with pytest.raises(ValueError):
        jwt_claims(token)


@pytest.mark.parametrize(
    ("value", "privileged"),
    [
        (SERVICE_JWT, True),
        ("sb_secret_abc123", True),
        (ANON_JWT, False),
        ("sb_publishable_abc123", False),
        ("plain text", False),
    ],
)
def test_is_privileged_key(value: str, privileged: bool) -> None:
    assert is_privileged_key(value) is privileged


def test_find_service_role_keys_by_name_and_by_value() -> None:
    environ = {
        "SUPABASE_SERVICE_ROLE_KEY": "anything",
        "SOME_OTHER_NAME": SERVICE_JWT,
        "SUPABASE_ANON_KEY": ANON_JWT,
        "PATH": "/usr/bin",
    }
    assert find_service_role_keys(environ) == ["SOME_OTHER_NAME", "SUPABASE_SERVICE_ROLE_KEY"]


def test_guard_raises_when_a_service_key_is_present() -> None:
    with pytest.raises(ServiceRoleKeyPresentError, match="SUPABASE_SECRET_KEY"):
        assert_no_service_role({"SUPABASE_SECRET_KEY": "sb_secret_x"})


def test_guard_passes_with_only_the_anon_key() -> None:
    assert_no_service_role({"SUPABASE_ANON_KEY": ANON_JWT})


def test_guard_aborts_a_real_pytest_run() -> None:
    """End to end: with a service-role key in the environment, pytest refuses to start."""
    env = {**os.environ, "SUPABASE_SERVICE_ROLE_KEY": SERVICE_JWT}
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(Path(__file__).parent),
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == pytest.ExitCode.USAGE_ERROR
    assert "Refusing to run the isolation tests" in run.stderr + run.stdout


def test_load_settings_from_environment() -> None:
    settings = load_settings({"SUPABASE_URL": "http://x/", "SUPABASE_ANON_KEY": ANON_JWT})
    assert settings == Settings(url="http://x", anon_key=ANON_JWT)


def test_load_settings_from_cli_keeps_only_url_and_anon_key() -> None:
    status = json.dumps(
        {"API_URL": "http://cli", "ANON_KEY": ANON_JWT, "SERVICE_ROLE_KEY": SERVICE_JWT}
    )
    settings = load_settings({}, status_json=lambda: status)
    assert settings == Settings(url="http://cli", anon_key=ANON_JWT)


def test_load_settings_rejects_a_service_key_posing_as_anon() -> None:
    with pytest.raises(ServiceRoleKeyPresentError):
        load_settings({"SUPABASE_URL": "http://x", "SUPABASE_ANON_KEY": SERVICE_JWT})


def test_eq_filters() -> None:
    assert eq_filters({"id": "1", "day": "2026-01-01"}) == {"id": "eq.1", "day": "eq.2026-01-01"}


def test_parse_reads_rows_count_and_error_code() -> None:
    rows = httpx2.Response(200, json=[{"id": 1}])
    assert parse_response(rows) == Result(status=200, rows=[{"id": 1}], affected=None, code=None)

    updated = httpx2.Response(204, headers={"content-range": "*/0"})
    assert parse_response(updated) == Result(status=204, rows=[], affected=0, code=None)

    denied = httpx2.Response(403, json={"code": "42501", "message": "denied"})
    assert parse_response(denied) == Result(status=403, rows=[], affected=None, code="42501")

    returned = httpx2.Response(200, json=7)
    assert parse_response(returned) == Result(
        status=200, rows=[], affected=None, code=None, value=7
    )

    returned_object = httpx2.Response(200, json={"code": "not-an-error"})
    assert parse_response(returned_object) == Result(
        status=200, rows=[], affected=None, code=None, value={"code": "not-an-error"}
    )


# ── pointed at a local database only ───────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "url", ["http://127.0.0.1:54321", "http://localhost:54321", "http://[::1]:54321"]
)
def test_local_targets_are_allowed(url: str) -> None:
    assert_local_target(url)


@pytest.mark.parametrize(
    "url",
    ["https://abcdefgh.supabase.co", "http://10.0.0.5:54321", "http://127.0.0.1.evil.example"],
)
def test_remote_targets_are_refused(url: str) -> None:
    with pytest.raises(NotLocalError, match="Refusing to run"):
        assert_local_target(url)


def test_suite_refuses_a_remote_url_end_to_end() -> None:
    """A real pytest run pointed at a hosted project stops before any test touches it."""
    env = {
        **os.environ,
        "SUPABASE_URL": "https://abcdefgh.supabase.co",
        "SUPABASE_ANON_KEY": ANON_JWT,
    }
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(Path(__file__).parent / "test_race.py"),
            "-q",
            "-p",
            "no:cacheprovider",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == pytest.ExitCode.USAGE_ERROR
    assert "Refusing to run the isolation tests against" in run.stdout + run.stderr


def test_container_name_comes_from_project_id(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text('project_id = "renamed"\n\n[api]\nport = 54321\n')
    assert db_container_name(config) == "supabase_db_renamed"


def test_the_real_config_names_the_container() -> None:
    config = Path(__file__).resolve().parents[2] / "config.toml"
    assert db_container_name(config) == "supabase_db_litlens"


def test_missing_project_id_is_named_as_the_cause(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[api]\nport = 54321\n")
    with pytest.raises(NotLocalError, match="has no project_id"):
        db_container_name(config)


def test_a_missing_container_is_explained(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text('project_id = "renamed"\n')
    with pytest.raises(NotLocalError) as error:
        local_db_container(config, is_running=lambda _name: False)
    message = str(error.value)
    assert "supabase_db_renamed" in message
    assert "project_id" in message
    assert str(config) in message


def test_a_running_container_is_returned(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text('project_id = "renamed"\n')
    assert local_db_container(config, is_running=lambda name: name == "supabase_db_renamed") == (
        "supabase_db_renamed"
    )


# ── pgTAP files are safe to run against the hosted project ────────────────────────────────

SUPABASE_TESTS = Path(__file__).resolve().parents[1]
SAFE = "begin;\nselect plan(1);\nselect ok(true);\nselect * from finish();\nrollback;\n"


def test_a_rolled_back_file_is_safe() -> None:
    assert pgtap_remote_hazards(SAFE) == []


def test_end_inside_a_function_body_is_not_a_commit() -> None:
    body = (
        "create function pg_temp.f() returns int language plpgsql as $$\n"
        "begin\n  return 1;\nend;\n$$;\n"
    )
    assert pgtap_remote_hazards(SAFE.replace("select plan(1);", "select plan(1);\n" + body)) == []


def test_dblink_inside_a_function_body_is_still_flagged() -> None:
    body = (
        "create function pg_temp.f() returns void language sql as "
        "$f$ select dblink_exec('x', 'y') $f$;\n"
    )
    problems = pgtap_remote_hazards(SAFE.replace("select plan(1);", "select plan(1);\n" + body))
    assert any("dblink" in p for p in problems), problems


def test_comments_may_mention_commit() -> None:
    sql = "-- never commit here\n/* or END; */\n" + SAFE
    assert pgtap_remote_hazards(sql) == []


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("select 1;\nrollback;", "does not open with begin;"),
        ("begin;\nselect 1;\ncommit;", "does not close with rollback;"),
        ("begin;\nselect 1;", "does not close with rollback;"),
        ("begin;\ninsert into t values (1);\ncommit;\nbegin;\nrollback;", "'commit'"),
        ("begin;\nselect 1;\nend;\nbegin;\nrollback;", "'end;'"),
        ("begin;\nselect dblink_exec('x', 'delete from t');\nrollback;", "'dblink'"),
        ("begin;\nselect pg_background_launch('x');\nrollback;", "'pg_background'"),
        ("begin;\n\\c postgres\nrollback;", "'\\\\'"),
        ("", "does not open with begin;"),
    ],
)
def test_anything_that_could_leave_changes_behind_is_flagged(sql: str, reason: str) -> None:
    assert any(reason in problem for problem in pgtap_remote_hazards(sql)), pgtap_remote_hazards(
        sql
    )


def test_every_sql_file_under_supabase_tests_is_safe_for_remote() -> None:
    """`supabase test db --remote` runs these against the hosted project (slice 0.5, B2)."""
    files = sorted(SUPABASE_TESTS.rglob("*.sql"))
    assert len(files) >= 4, files  # the four pgTAP files, at least
    unsafe = {
        str(f.relative_to(SUPABASE_TESTS)): pgtap_remote_hazards(f.read_text()) for f in files
    }
    assert {name: why for name, why in unsafe.items() if why} == {}


def test_the_race_test_is_not_a_sql_file() -> None:
    """The race test commits on purpose, so it must never be picked up by `supabase test db`."""
    race = SUPABASE_TESTS / "isolation" / "sql" / "race_global_ceiling.psql"
    assert race.exists()
    assert not any("race" in f.name for f in SUPABASE_TESTS.rglob("*.sql"))


# ── pgTAP files must work in a hosted session, whose search_path lacks `extensions` ──────────

WITH_PATH = (
    'begin;\nset local search_path = "$user", public, extensions;\n'
    "select plan(1);\nselect ok(true);\nselect * from finish();\nrollback;\n"
)


def test_a_file_that_sets_the_path_before_plan_is_portable() -> None:
    assert pgtap_sets_extensions_path(WITH_PATH)
    assert pgtap_remote_hazards(WITH_PATH) == []  # and the line itself is not a hazard


@pytest.mark.parametrize(
    "sql",
    [
        SAFE,  # no search_path line at all
        WITH_PATH.replace("extensions", "public"),  # a path without extensions
        WITH_PATH.replace("set local search_path", "set search_path"),  # not transaction-local
        # the setting comes after the first plan(): too late
        SAFE.replace(
            "select ok(true);", "set local search_path = public, extensions;\nselect ok(true);"
        ),
        WITH_PATH.replace('set local search_path = "$user", public, extensions;', "-- extensions"),
        "",
    ],
)
def test_a_file_without_the_path_before_plan_is_not_portable(sql: str) -> None:
    assert not pgtap_sets_extensions_path(sql)


def test_every_pgtap_file_sets_the_extensions_path() -> None:
    files = sorted(SUPABASE_TESTS.rglob("*.sql"))
    assert len(files) >= 4, files
    missing = [
        str(f.relative_to(SUPABASE_TESTS))
        for f in files
        if not pgtap_sets_extensions_path(f.read_text())
    ]
    assert missing == []

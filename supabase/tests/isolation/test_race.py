"""Races: the global ceiling (D24), and the upload limits (R4, slice 1.1).

Check-and-count must happen in one statement, or simultaneous requests can both take the last
unit, and no test that calls one at a time can tell. The race itself is SQL
(sql/race_global_ceiling.psql) because it needs twenty real database connections at once.

It commits to the database it runs in, so it runs only behind three guards:
  1. no service-role key in the environment (pytest_configure, shared with the whole suite);
  2. the suite is pointed at a local Supabase (the `settings` fixture);
  3. it reaches the database only through `docker exec` into the local container named from
     project_id in supabase/config.toml, and the SQL itself refuses to run unless the database
     holds the seeded test users, which only local and CI databases have.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from supa import Settings, local_db_container

SUPABASE_DIR = Path(__file__).resolve().parents[2]
RACE_SQL = Path(__file__).parent / "sql" / "race_global_ceiling.psql"


UPLOAD_RACE_SQL = Path(__file__).parent / "sql" / "race_upload_limits.psql"
EMBEDDING_RACE_SQL = Path(__file__).parent / "sql" / "race_embedding_tokens.psql"
FIND_PAPERS_RACE_SQL = Path(__file__).parent / "sql" / "race_find_papers.psql"


def _run_race(container: str, script: Path = RACE_SQL) -> dict[str, Any]:
    run = subprocess.run(
        [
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
            f"db_host={container}",
            "-f",
            "-",
        ],
        input=script.read_text(),
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert run.returncode == 0, f"race script failed:\n{run.stderr}"
    last_line = [line for line in run.stdout.splitlines() if line.strip()][-1]
    return json.loads(last_line)


def test_twenty_simultaneous_questions_respect_a_ceiling_of_five(settings: Settings) -> None:
    container = local_db_container(SUPABASE_DIR / "config.toml")
    assert _run_race(container) == {
        "succeeded": 5,  # exactly five get through
        "ceiling_reached": 15,  # the rest are refused cleanly, with the right code
        "other_errors": [],  # and nothing fails any other way (e.g. a constraint error)
        "global_weighted": 5,  # the global counter is exact
        "personal_questions": 5,  # only those who got through were charged
        "leftover_racers": 0,  # and the committed setup was undone
    }


def test_simultaneous_uploads_cannot_pass_the_paper_or_size_limit(settings: Settings) -> None:
    """R4: ten inserts at once for a student with room for two (see the SQL for the setup)."""
    container = local_db_container(SUPABASE_DIR / "config.toml")
    assert _run_race(container, UPLOAD_RACE_SQL) == {
        "counter_added": 2,
        "counter_refused": 8,
        "counter_holds": 30,
        "filler_added": 2,
        "filler_refused": 8,
        "filler_bytes": 50 * 1024 * 1024,
        "other_errors": [],
        "leftover_racers": 0,
    }


def test_simultaneous_embeddings_respect_the_allowance_and_no_token_is_lost(
    settings: Settings,
) -> None:
    """Slice 2.2: 25 embeddings at once for a session allowed 10; 20 adds of 100 tokens at once."""
    container = local_db_container(SUPABASE_DIR / "config.toml")
    assert _run_race(container, EMBEDDING_RACE_SQL) == {
        "embeddings_succeeded": 10,  # exactly the allowance gets through
        "embeddings_refused": 15,  # the rest are refused cleanly, with the right code
        "tokens_succeeded": 20,
        "other_errors": [],
        "embeddings_counted": 10,
        "input_tokens_counted": 2000,  # 20 x 100: no lost update
        "leftover": 0,
    }


def test_simultaneous_searches_and_turns_respect_the_allowance_and_the_line(
    settings: Settings,
) -> None:
    """D44: 15 searches at once for a session allowed 5; 20 callers wanting a turn at arXiv.

    arXiv's limit is for the whole site, so the turns are handed out in the database: with a line
    allowed to be 9 s long and 3 s between turns, exactly four callers get a place (0, 3, 6 and 9
    s) and the rest are refused rather than queued, so a flood cannot lengthen the line.
    """
    container = local_db_container(SUPABASE_DIR / "config.toml")
    assert _run_race(container, FIND_PAPERS_RACE_SQL) == {
        "searches_succeeded": 5,
        "searches_refused": 10,
        "searches_counted": 5,
        "turns_given": 4,
        "turns_refused": 16,
        "turn_seconds": [0, 3, 6, 9],
        "other_errors": [],
        "leftover": 0,
    }

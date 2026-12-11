"""The upload limits are exact, and the database's per-file limit equals the code's."""

import re
from pathlib import Path

from litlens_core import limits

MIGRATIONS = Path(__file__).resolve().parents[3] / "supabase" / "migrations"

# `20 * 1024 * 1024`, or a plain integer: the only shapes a byte limit is written in.
_NUMBER = r"\d+(?:\s*\*\s*\d+)*"
_INSERT = re.compile(
    r"insert\s+into\s+storage\.buckets\s*\(([^)]*)\)\s*values\s*\(([^)]*)\)", re.IGNORECASE
)
_UPDATE = re.compile(
    rf"update\s+storage\.buckets\s+set\s+file_size_limit\s*=\s*({_NUMBER})\s+where\s+id\s*=\s*'papers'",
    re.IGNORECASE,
)


def evaluate(expression: str) -> int:
    """The value of `20 * 1024 * 1024` or `5242880`: integers joined by `*`, nothing else."""
    if not re.fullmatch(_NUMBER, expression.strip()):
        raise ValueError(f"not a plain byte count: {expression!r}")
    product = 1
    for factor in expression.split("*"):
        product *= int(factor)
    return product


def papers_bucket_limit(migrations: Path) -> int:
    """The per-file limit the migrations leave on the `papers` bucket (the last one wins).

    Understands the original insert and a later `update ... where id = 'papers'`. Any other
    mention of file_size_limit fails loudly: a test that quietly checked the wrong thing would
    be worse than none.
    """
    limit: int | None = None
    for path in sorted(migrations.glob("*.sql")):
        sql = re.sub(r"--[^\n]*", "", path.read_text())
        understood = 0
        for match in _INSERT.finditer(sql):
            columns = [c.strip().lower() for c in match.group(1).split(",")]
            values = [v.strip() for v in match.group(2).split(",")]
            if "file_size_limit" in columns and values[columns.index("id")] == "'papers'":
                limit = evaluate(values[columns.index("file_size_limit")])
                understood += 1
        for match in _UPDATE.finditer(sql):
            limit = evaluate(match.group(1))
            understood += 1
        mentions = len(re.findall(r"file_size_limit", sql, re.IGNORECASE))
        # Each understood statement mentions the column once (an insert lists it in its columns).
        assert mentions == understood, f"{path.name}: a file_size_limit this test cannot read"
    assert limit is not None, "no migration sets a file_size_limit for the papers bucket"
    return limit


# ── the constants ────────────────────────────────────────────────────────────────────────────


def test_the_limits_are_exact_and_in_binary_units() -> None:
    assert limits.MAX_FILE_BYTES == 20_971_520
    assert limits.MAX_STUDENT_BYTES == 52_428_800
    assert limits.MAX_PAPERS == 30
    assert limits.MAX_PAGES == 60


def test_one_file_can_never_be_larger_than_a_students_whole_allowance() -> None:
    assert limits.MAX_FILE_BYTES < limits.MAX_STUDENT_BYTES


# ── the helpers that read the migrations ─────────────────────────────────────────────────────


def test_evaluate_reads_products_and_plain_numbers() -> None:
    assert evaluate("20 * 1024 * 1024") == 20_971_520
    assert evaluate(" 5242880 ") == 5_242_880
    assert evaluate("7") == 7


def test_evaluate_refuses_anything_else() -> None:
    for text in ["20 MB", "1024 ** 2", "__import__('os')", "", "2 + 2", "20 * x"]:
        try:
            evaluate(text)
        except ValueError:
            continue
        raise AssertionError(f"accepted {text!r}")


def _migration(tmp_path: Path, name: str, sql: str) -> Path:
    (tmp_path / name).write_text(sql)
    return tmp_path


def test_the_insert_is_read(tmp_path: Path) -> None:
    sql = (
        "insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)\n"
        "values ('papers', 'papers', false, 20 * 1024 * 1024, array['application/pdf']);"
    )
    # array[...] holds no ")" so the values group is read whole.
    assert papers_bucket_limit(_migration(tmp_path, "1_a.sql", sql)) == 20_971_520


def test_a_later_update_wins(tmp_path: Path) -> None:
    first = (
        "insert into storage.buckets (id, name, public, file_size_limit)\n"
        "values ('papers', 'papers', false, 52428800);"
    )
    _migration(tmp_path, "1_a.sql", first)
    _migration(
        tmp_path,
        "2_b.sql",
        "update storage.buckets set file_size_limit = 10 * 1024 * 1024 where id = 'papers';",
    )
    assert papers_bucket_limit(tmp_path) == 10 * 1024 * 1024


def test_a_file_size_limit_it_cannot_read_fails_loudly(tmp_path: Path) -> None:
    _migration(
        tmp_path,
        "1_a.sql",
        "insert into storage.buckets (id, file_size_limit) values ('papers', 100);\n"
        "update storage.buckets set file_size_limit = least(1, 2) where id = 'papers';",
    )
    try:
        papers_bucket_limit(tmp_path)
    except AssertionError as error:
        assert "cannot read" in str(error)
    else:
        raise AssertionError("an unreadable limit was ignored")


def test_comments_that_mention_the_column_are_ignored(tmp_path: Path) -> None:
    sql = (
        "-- file_size_limit is a backstop\n"
        "insert into storage.buckets (id, file_size_limit) values ('papers', 5);"
    )
    assert papers_bucket_limit(_migration(tmp_path, "1_a.sql", sql)) == 5


# ── the real thing: the database and the code agree ──────────────────────────────────────────


def test_the_papers_bucket_limit_in_the_migrations_equals_the_core_constant() -> None:
    assert papers_bucket_limit(MIGRATIONS) == limits.MAX_FILE_BYTES


def _sql_constant(sql: str, name: str) -> int:
    found = re.findall(rf"^\s*{name}\s+constant\s+\w+\s*:=\s*({_NUMBER});", sql, re.MULTILINE)
    assert found, f"no constant {name} in the migrations"
    return evaluate(found[-1])  # the last definition wins


def test_the_upload_limits_trigger_uses_the_core_constants() -> None:
    """The database trigger repeats two limits in SQL; they must not drift from these."""
    sql = "\n".join(p.read_text() for p in sorted(MIGRATIONS.glob("*.sql")))
    assert _sql_constant(sql, "max_papers") == limits.MAX_PAPERS
    assert _sql_constant(sql, "max_student_bytes") == limits.MAX_STUDENT_BYTES


def test_sql_constants_are_read_and_the_last_wins() -> None:
    sql = "  max_papers constant integer := 3;\n  max_papers  constant integer := 2 * 5;\n"
    assert _sql_constant(sql, "max_papers") == 10


def test_the_database_allows_as_many_topics_as_the_constant_says() -> None:
    migrations = Path(__file__).resolve().parents[3] / "supabase" / "migrations"
    sql = (migrations / "20261214090000_topics.sql").read_text()
    assert _sql_constant(sql, "max_topics") == limits.MAX_TOPICS

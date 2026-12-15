"""The local copy of the demo papers, and the question vectors."""

# Test fakes are lambdas, which strict mode cannot type.
# pyright: reportUnknownLambdaType=false, reportUnknownArgumentType=false
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import corpus
from golden import Gold
from litlens_worker import app as modal_app

PAPERS = [{"id": "p1", "arxiv_id": "2309.15217", "title": "Ragas"}]
CHUNKS: list[dict[str, Any]] = [
    {"id": "c1", "paper_id": "p1", "text": "Faithfulness refers\nto  the idea.", "page_start": 3},
    {"id": "c2", "paper_id": "p2", "text": "Faithfulness refers to the idea.", "page_start": 1},
]


def written(tmp_path: Path) -> Path:
    path = tmp_path / "corpus.json"
    path.write_text(json.dumps({"papers": PAPERS, "chunks": CHUNKS}))
    return path


@pytest.mark.parametrize(
    "output",
    ['Initialising\n{"rows": [{"a": 1}]}', '{"data": {"rows": [{"a": 1}]}}'],
)
def test_rows_reads_both_shapes_the_cli_prints(output: str) -> None:
    assert corpus._rows(output) == [{"a": 1}]


def test_hosted_queries_are_read_only(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def run(command: list[str], **_: object) -> SimpleNamespace:
        commands.append(command)
        return SimpleNamespace(stdout='{"rows": []}')

    monkeypatch.setattr(subprocess, "run", run)
    assert corpus.hosted("select 1") == []
    assert {"--remote", "--read-only"} <= set(commands[0])


def test_export_writes_each_papers_passages_and_read_gives_them_back(tmp_path: Path) -> None:
    asked: list[str] = []

    def query(sql: str) -> list[dict[str, Any]]:
        asked.append(sql)
        found = PAPERS if "public.papers" in sql else [CHUNKS[0]]
        return [{"row": r} for r in found]

    path = tmp_path / "cache" / "corpus.json"
    assert corpus.export(query, path) == (1, 1)
    assert corpus.read(path) == (PAPERS, [CHUNKS[0]])
    assert corpus.DEMO in asked[0]  # only ever the demo collection
    assert "'p1'" in asked[1]


def test_paper_ids_are_found_by_arxiv_id() -> None:
    assert corpus.paper_ids(PAPERS) == {"ragas": "p1"}


def test_gold_matching_ignores_spacing_but_not_the_paper() -> None:
    gold = Gold("ragas", 3, 3, "Faithfulness refers to the\nidea.")
    assert corpus.squash(" a \n b ") == "a b"
    assert corpus.holds(CHUNKS[0]["text"], gold)
    assert not corpus.holds("Faithfulness is the idea.", gold)
    assert [c["id"] for c in corpus.gold_chunks(CHUNKS, "p1", gold)] == ["c1"]


def test_psql_only_reaches_the_local_container(monkeypatch: pytest.MonkeyPatch) -> None:
    commands: list[list[str]] = []

    def run(command: list[str], **_: object) -> SimpleNamespace:
        commands.append(command)
        return SimpleNamespace(returncode=0, stdout=" 1 \n", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    assert corpus.psql("select 1") == "1"
    assert commands[0][:4] == ["docker", "exec", "-i", corpus.DB_CONTAINER]


def test_psql_raises_what_the_database_said(monkeypatch: pytest.MonkeyPatch) -> None:
    failed = SimpleNamespace(returncode=1, stdout="", stderr="ERROR: no\n")
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: failed)
    with pytest.raises(RuntimeError, match="ERROR: no"):
        corpus.psql("select")


def test_insert_sql_names_the_columns() -> None:
    sql = corpus.insert_sql("papers", PAPERS)
    assert sql.startswith('insert into public.papers ("id", "arxiv_id", "title") select')
    assert "jsonb_populate_recordset(null::public.papers" in sql


def test_any_word_sql_changes_only_the_keyword_query_and_the_name() -> None:
    create = "CREATE OR REPLACE FUNCTION public."
    definition = f"{create}hybrid_search(q text) x {corpus.ALL_WORDS} y"
    assert corpus.any_word_sql(definition) == (
        f"{create}{corpus.ANY_WORD_FUNCTION}(q text) x {corpus.ANY_WORD} y"
    )
    with pytest.raises(ValueError, match="no longer"):
        corpus.any_word_sql("CREATE FUNCTION public.hybrid_search(q text)")


def test_the_variants_can_be_built_from_either_kind_of_live_function() -> None:
    create = "CREATE OR REPLACE FUNCTION public."
    for live in (corpus.ALL_WORDS, corpus.ANY_WORD):
        definition = f"{create}hybrid_search(q text) x {live} y"
        assert corpus.any_word_sql(definition) == (
            f"{create}{corpus.ANY_WORD_FUNCTION}(q text) x {corpus.ANY_WORD} y"
        )
        assert corpus.all_words_sql(definition) == (
            f"{create}{corpus.ALL_WORDS_FUNCTION}(q text) x {corpus.ALL_WORDS} y"
        )
    with pytest.raises(ValueError, match="no longer"):
        corpus.all_words_sql("CREATE FUNCTION public.hybrid_search(q text)")


def test_load_replaces_the_demo_papers_then_adds_the_second_search(tmp_path: Path) -> None:
    ran: list[str] = []

    def run(sql: str) -> str:
        ran.append(sql)
        return f"CREATE FUNCTION public.hybrid_search() {corpus.ALL_WORDS}"

    corpus.load(written(tmp_path), run)
    replaced, _, added = ran
    assert replaced.startswith("begin;") and replaced.endswith("commit;")
    assert f"delete from public.papers where collection_id = '{corpus.DEMO}'" in replaced
    assert corpus.ANY_WORD in added and corpus.ALL_WORDS in added
    assert f"public.{corpus.ALL_WORDS_FUNCTION} to service_role" in added
    assert f"public.{corpus.ANY_WORD_FUNCTION}, " in added


def status(url: str) -> SimpleNamespace:
    return SimpleNamespace(stdout=f'Stopped: x\nAPI_URL="{url}"\nSERVICE_ROLE_KEY="key"\n')


def test_local_keys_come_from_supabase_status(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: status("http://127.0.0.1:54321"))
    assert corpus.local_keys() == ("http://127.0.0.1:54321", "key")


def test_local_keys_refuses_another_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(subprocess, "run", lambda *_, **__: status("https://x.supabase.co"))
    with pytest.raises(RuntimeError, match="this machine"):
        corpus.local_keys()


def test_only_new_questions_are_embedded(tmp_path: Path) -> None:
    path = tmp_path / "cache" / "vectors.json"
    sent: list[list[str]] = []

    def embed(texts: list[str]) -> list[list[float]]:
        sent.append(texts)
        return [[float(len(t))] for t in texts]

    assert corpus.read_vectors(path) == {}
    assert corpus.add_vectors(["a", "bb", "a"], embed, path) == 2
    assert corpus.add_vectors(["bb", "ccc"], embed, path) == 1
    assert corpus.add_vectors(["a"], embed, path) == 0
    assert sent == [["a", "bb"], ["ccc"]]
    assert corpus.read_vectors(path) == {"a": [1.0], "bb": [2.0], "ccc": [3.0]}


def test_hosted_embed_calls_the_worker_function(monkeypatch: pytest.MonkeyPatch) -> None:
    class Run:
        def __enter__(self) -> None: ...
        def __exit__(self, *_: object) -> None: ...

    monkeypatch.setattr(modal_app, "app", SimpleNamespace(run=Run))
    monkeypatch.setattr(
        modal_app, "embed_questions", SimpleNamespace(remote=lambda qs: [[1.0]] * len(qs))
    )
    assert corpus.hosted_embed(["a", "b"]) == [[1.0], [1.0]]

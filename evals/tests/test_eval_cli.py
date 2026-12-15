"""The commands, with the database, the models and the network faked."""

# Test fakes are lambdas, which strict mode cannot type.
# pyright: reportUnknownLambdaType=false, reportUnknownArgumentType=false
# pyright: reportUnknownMemberType=false, reportPrivateUsage=false

import json
from pathlib import Path
from typing import Any

import pytest

import cli
import corpus
import golden
import judge
import metrics
import runner
from litlens_core.llm import ProviderExhaustedError


def signed(approved: bool = False) -> golden.GoldenSet:
    found = golden.load()
    word = "a person" if approved else "pending"
    return golden.GoldenSet(found.items, "a model", word, word, found.fingerprint)


@pytest.fixture(autouse=True)
def elsewhere(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Results go to a temporary folder, and the set reads as not signed off."""
    monkeypatch.setattr(cli, "results_folder", lambda approved: tmp_path)
    found = signed()
    monkeypatch.setattr(golden, "load", lambda: found)
    ids = {key: f"id-{key}" for key in golden.PAPER_KEYS.values()}
    monkeypatch.setattr(corpus, "read", lambda: ([], []))
    monkeypatch.setattr(corpus, "paper_ids", lambda _: ids)
    monkeypatch.setattr(corpus, "read_vectors", lambda: {})
    monkeypatch.setattr(cli, "database", lambda keyword: keyword)
    # Never the real ledger of this machine's quota.
    monkeypatch.setenv("LITLENS_EVAL_LEDGER", str(tmp_path / "ledger.jsonl"))


REAL_RESULTS_FOLDER = cli.results_folder


def test_draft_results_stay_in_the_ignored_cache() -> None:
    assert REAL_RESULTS_FOLDER(False).parts[-2:] == (".cache", "draft-results")
    assert REAL_RESULTS_FOLDER(True).parts[-2:] == ("evals", "results")


def test_git_sha_is_the_short_commit() -> None:
    assert len(cli.git_sha()) >= 7


def test_a_run_names_provider_models_and_prompt_versions() -> None:
    header = cli.run_header(runner.CONFIGS["20b-first"], signed())
    assert header["provider"] == "groq"
    assert header["models"][0] == runner.SMALL
    assert header["prompt_version"].startswith("answer@")
    assert header["judge_model"] == judge.JUDGE_MODEL
    assert len(header["judge_prompts"]) == 3
    assert header["signed_off"] is False


def test_a_saved_run_is_carried_on_only_if_nothing_changed(tmp_path: Path) -> None:
    header = cli.run_header(runner.CONFIGS["baseline"], signed())
    path = tmp_path / "deep" / "baseline.json"
    fresh = cli.open_run(path, header)
    assert fresh["items"] == {} and "started_at" in fresh["run"]
    fresh["items"]["A01"] = {"x": 1}
    cli.save(path, fresh)
    assert cli.open_run(path, {**header, "git_sha": "newer"})["items"] == {"A01": {"x": 1}}
    with pytest.raises(SystemExit, match="top_n, golden"):
        cli.open_run(path, {**header, "top_n": 5, "golden": "other"})


def test_services_refuse_a_model_when_there_is_none() -> None:
    svc = cli.services({}, None, runner.CONFIGS["baseline"].settings())
    with pytest.raises(AssertionError):
        svc.client()


def test_database_connects_to_the_local_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    monkeypatch.setattr(corpus, "local_keys", lambda: ("http://127.0.0.1:1", "key"))
    assert isinstance(cli.database("any"), runner.EvalDb)


@pytest.mark.parametrize(
    ("holding", "code", "says"),
    [
        ([{"page_start": 3, "page_end": 3}], 0, "40 answerable, 20 unanswerable"),
        ([], 1, "not in ragas word for word"),
        ([{"page_start": 99, "page_end": 99}], 1, "has it on pages [(99, 99)]"),
    ],
)
def test_check_reports_a_passage_that_is_not_where_it_says(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    holding: list[dict[str, int]],
    code: int,
    says: str,
) -> None:
    only = golden.parse(
        "### A01 · what\n\n**Question:** q?\n\n**Reference answer:** r\n\n"
        "**Gold:** ragas, p. 3\n\n> text\n"
    )
    found = signed() if code == 0 else only
    if code == 0:
        monkeypatch.setattr(
            corpus,
            "gold_chunks",
            lambda chunks, paper, gold: [
                {"page_start": gold.page_start, "page_end": gold.page_end}
            ],
        )
    else:
        monkeypatch.setattr(corpus, "gold_chunks", lambda *_: holding)
    monkeypatch.setattr(golden, "load", lambda: found)
    assert cli.check() == code
    assert says in capsys.readouterr().out


def test_vectors_embeds_the_questions_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[list[str]] = []

    def add(questions: list[str], embed: object) -> int:
        asked.append(questions)
        return len(questions)

    monkeypatch.setattr(corpus, "add_vectors", add)
    assert cli.vectors(["U15"]) == 0
    assert cli.vectors([]) == 0
    assert [len(q) for q in asked] == [1, 60]


def test_retrieval_compares_four_variants_on_the_five_draft_questions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[str, str, int, float]] = []

    def retrieve(item: golden.Item, db: str, svc: Any, ids: object) -> dict[str, object]:
        seen.append((item.id, db, svc.settings.top_n, svc.settings.min_similarity))
        return {"found": [db == "any"] * len(item.golds), "best_similarity": 0.9}

    monkeypatch.setattr(runner, "retrieve", retrieve)
    assert cli.retrieval([]) == 0
    saved = json.loads((tmp_path / "retrieval.json").read_text())
    assert {k: v["recall"] for k, v in saved["variants"].items()} == {
        "all-words@5": 0.0,
        "all-words@10": 0.0,
        "any-words@5": 1.0,
        "any-words@10": 1.0,
    }
    assert {s[0] for s in seen} == set(golden.BEFORE_SIGN_OFF)
    assert {s[3] for s in seen} == {0.0}
    assert len(saved["thresholds"]) == len(cli.THRESHOLDS)


def answered(item: golden.Item) -> dict[str, Any]:
    return {
        "id": item.id,
        "question": item.question,
        "status": "answered",
        "sentences": [{"text": "s", "cites": [1]}],
        "passages": {"1": "p"},
        "not_covered": None,
        "sources_sent": 10,
        "model": "m",
        "usage": {"input_tokens": 1, "output_tokens": 1},
        "first_delta_s": 1.0,
    }


def fake_models(monkeypatch: pytest.MonkeyPatch, stop_at: str = "") -> list[str]:
    calls: list[str] = []

    def answer(item: golden.Item, *_: object) -> dict[str, Any]:
        if item.id == stop_at:
            raise runner.OutOfQuotaError(item.id)
        calls.append(f"answer {item.id}")
        return answered(item)

    def judged(record: dict[str, Any], *_: object) -> dict[str, Any]:
        calls.append(f"judge {record['id']}")
        verdicts = [{"verdict": "supported", "supporting": [1]}]
        return {**record, "verdicts": verdicts, "judge": {}}

    monkeypatch.setenv("GROQ_API_KEY", "not-a-real-key")
    monkeypatch.setattr(runner, "answer", answer)
    monkeypatch.setattr(judge, "judge", judged)
    return calls


def test_a_run_saves_each_question_and_does_not_repeat_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    calls = fake_models(monkeypatch)
    assert cli.run("baseline", ["A01", "A13"]) == 0
    assert calls == ["answer A01", "judge A01", "answer A13", "judge A13"]
    assert cli.run("baseline", ["A01", "A13"]) == 0
    assert len(calls) == 4
    assert '"faithfulness": 1.0' in capsys.readouterr().out


def test_a_run_out_of_quota_keeps_what_it_has(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_models(monkeypatch, stop_at="A13")
    assert cli.run("baseline", ["A01", "A13"]) == 2
    assert list(json.loads((tmp_path / "baseline.json").read_text())["items"]) == ["A01"]


def test_a_judge_out_of_quota_stops_the_run_too(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_models(monkeypatch)

    def out(*_: object) -> dict[str, Any]:
        raise ProviderExhaustedError(retry_after=3600, daily=True)

    monkeypatch.setattr(judge, "judge", out)
    assert cli.run("baseline", ["A01"]) == 2
    assert list(json.loads((tmp_path / "baseline.json").read_text())["items"]) == ["A01"]


def test_one_half_or_named_questions_but_not_both() -> None:
    found = golden.load()
    assert [i.id for i in cli.chosen(found, ["A01"], None)] == ["A01"]
    with pytest.raises(ValueError, match="not both"):
        cli.chosen(found, ["A01"], "report")


def test_a_report_can_cover_one_half(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    found = golden.parse(golden.GOLDEN.read_text())
    both = {i: answered(found.items[n]) for i, n in (("A01", 0), ("A04", 3))}
    cli.save(tmp_path / "baseline.json", {"run": {}, "items": both})
    seen: list[list[str]] = []
    monkeypatch.setattr(
        metrics, "summary", lambda items, records: seen.append(sorted(records)) or {}
    )
    monkeypatch.setattr(
        golden,
        "load",
        lambda: golden.GoldenSet(found.items, "m", "p", "d", "f", found.report_half),
    )
    monkeypatch.setattr(cli, "results_folder", lambda approved: tmp_path)
    assert cli.report("baseline", "report") == 0
    assert cli.report("baseline", "tune") == 0
    assert cli.report("baseline") == 0
    assert seen == [["A04"], ["A01"], ["A01", "A04"]]


def test_a_run_needs_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="GROQ_API_KEY"):
        cli.run("baseline", [])


def test_hand_check_writes_a_sheet(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_models(monkeypatch)
    cli.run("baseline", ["A01"])
    assert cli.hand_check("baseline", 10) == 0
    assert "## A01." in (tmp_path / "baseline-judge-check.md").read_text()


def test_ids_of_splits_a_list() -> None:
    assert cli.ids_of(" A01, U15 ,") == ["A01", "U15"]


@pytest.mark.parametrize(
    ("argv", "called"),
    [
        (["check"], ("check",)),
        (["vectors", "--only", "A01"], ("vectors", ["A01"])),
        (["retrieval"], ("retrieval", [], None)),
        (["retrieval", "--half", "tune"], ("retrieval", [], "tune")),
        (["run", "top5", "--only", "A01,U15"], ("run", "top5", ["A01", "U15"], None, 100_000)),
        (
            ["run", "any-word", "--half", "report", "--max-tokens", "5"],
            ("run", "any-word", [], "report", 5),
        ),
        (["report", "baseline"], ("report", "baseline", None)),
        (["hand-check", "baseline"], ("hand_check", "baseline", 10)),
    ],
)
def test_main_calls_the_step_asked_for(
    monkeypatch: pytest.MonkeyPatch, argv: list[str], called: tuple[object, ...]
) -> None:
    monkeypatch.setattr(cli, "local_hour", lambda: 3)
    calls: list[tuple[object, ...]] = []
    for name in ("check", "vectors", "retrieval", "run", "report", "hand_check"):
        monkeypatch.setattr(cli, name, lambda *a, n=name: calls.append((n, *a)) or 0)
    assert cli.main(argv) == 0
    assert calls == [called]


def test_main_exports_and_loads(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    done: list[str] = []
    monkeypatch.setattr(corpus, "export", lambda: (10, 664))
    monkeypatch.setattr(corpus, "load", lambda: done.append("loaded"))
    assert cli.main(["export"]) == 0
    assert cli.main(["load"]) == 0
    assert done == ["loaded"]
    assert "10 papers, 664 passages" in capsys.readouterr().out


def test_main_says_why_a_question_may_not_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "local_hour", lambda: 3)
    with pytest.raises(SystemExit, match="not signed off"):
        cli.main(["run", "baseline", "--only", "A02"])


@pytest.mark.parametrize(("hour", "night"), [(22, False), (23, True), (3, True), (7, False)])
def test_night_is_eleven_to_seven(hour: int, night: bool) -> None:
    assert cli.is_night(hour) is night


def test_local_hour_is_an_hour_of_the_day() -> None:
    assert 0 <= cli.local_hour() <= 23


def test_a_daytime_run_is_refused_unless_asked_for(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(cli, "local_hour", lambda: 14)
    monkeypatch.setattr(cli, "run", lambda name, *_: calls.append(name) or 0)
    with pytest.raises(SystemExit, match="at night"):
        cli.main(["run", "baseline"])
    assert cli.main(["run", "baseline", "--daytime"]) == 0
    assert calls == ["baseline"]


def test_a_run_stops_before_its_token_cap(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_models(monkeypatch)
    # Tokens an earlier sitting spent, an hour ago: the cap counts them, not only this run's.
    ledger = runner.Ledger(tmp_path / "ledger.jsonl")
    ledger.add(runner.BIG, 5_000)
    assert cli.run("baseline", ["A01"], None, 10_000) == 3
    assert not (tmp_path / "baseline.json").exists()
    assert cli.run("baseline", ["A01"], None, 11_000) == 0


def test_the_cap_is_per_model_over_a_rolling_day_and_spans_sittings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_models(monkeypatch)
    ledger = runner.Ledger(tmp_path / "ledger.jsonl")
    # Spent 25 hours ago: outside the day, so it does not count.
    old = runner.Ledger(tmp_path / "ledger.jsonl", clock=lambda: ledger.clock() - 25 * 3600)
    old.add(runner.BIG, 99_000)
    assert cli.run("baseline", ["A01"], None, 10_000) == 0
    # Spent in two earlier sittings, 30 minutes apart, each under the cap: together over it.
    ledger.add(runner.BIG, 4_000)
    ledger.add(runner.BIG, 4_000)
    assert cli.run("baseline", ["A13"], None, 10_000) == 3
    assert "stopped at the cap of 10000 tokens per model in any 24 hours (8000 used)" in (
        capsys.readouterr().out
    )
    # Room for one more question (6,000) above what the day already holds lets it go on.
    assert cli.run("baseline", ["A13"], None, 14_000) == 0


def test_the_cap_is_set_by_the_busiest_model_not_by_their_sum(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_models(monkeypatch)
    ledger = runner.Ledger(tmp_path / "ledger.jsonl")
    ledger.add(runner.BIG, 6_000)
    ledger.add(runner.SMALL, 6_000)
    # Each model is at 6,000 of its own allowance, though together they are at 12,000.
    assert cli.run("baseline", ["A01"], None, 12_000) == 0


def test_a_run_records_its_own_spending(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_models(monkeypatch)
    seen: list[runner.Pacer] = []
    original = runner.Pacer

    def watching(*args: Any, **kwargs: Any) -> runner.Pacer:
        seen.append(original(*args, **kwargs))
        return seen[-1]

    monkeypatch.setattr(runner, "Pacer", watching)
    assert cli.run("baseline", ["A01"], None, 100_000) == 0
    assert seen[0].ledger is not None
    assert seen[0].ledger.path == tmp_path / "ledger.jsonl"

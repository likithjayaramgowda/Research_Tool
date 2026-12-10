"""The Modal wrapper, without a Modal account."""

import json
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

import pytest

from fakes import PAPER, FakeStore, pipeline
from litlens_worker import app
from litlens_worker.store import Job

ROOT = Path(__file__).resolve().parents[2]
SOURCE = Path(app.__file__).read_text()
LOCKED = {p["name"]: p["version"] for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]}


def test_at_most_two_workers() -> None:
    assert app.MAX_CONTAINERS == 2
    assert "max_containers=MAX_CONTAINERS" in SOURCE


def test_the_web_endpoint_requires_modals_proxy_token_and_only_chooses_a_job() -> None:
    decorator = '@modal.fastapi_endpoint(method="POST", requires_proxy_auth=True)'
    assert f"{decorator}\ndef wake(daily: bool = False)" in SOURCE
    assert SOURCE.count("fastapi_endpoint(") == 1  # and there is no other way in


@pytest.mark.parametrize(("daily", "started"), [(False, "queue"), (True, "cleanup")])
def test_wake_starts_the_job_it_was_asked_for(
    monkeypatch: pytest.MonkeyPatch, daily: bool, started: str
) -> None:
    spawned: list[str] = []
    monkeypatch.setattr(
        app, "process_queue", SimpleNamespace(spawn=lambda: spawned.append("queue"))
    )
    monkeypatch.setattr(app, "clean_up", SimpleNamespace(spawn=lambda: spawned.append("cleanup")))
    assert app.wake.local(daily=daily) == {"woken": True}
    assert spawned == [started]


@pytest.mark.parametrize("dry_run", [True, False])
def test_the_cleanup_wrapper_uses_the_service_key_and_passes_dry_run_on(
    monkeypatch: pytest.MonkeyPatch, dry_run: bool
) -> None:
    seen: list[tuple[object, ...]] = []

    def run(store: object, now: object, dry: bool) -> dict[str, int]:
        seen.append((store, dry))
        return {"papers": 0}

    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "service-key")
    monkeypatch.setattr("litlens_worker.cleanup.clean_up", run)
    assert app.clean_up.local(dry_run=dry_run) == {"papers": 0}
    ((store, passed),) = seen
    assert passed is dry_run
    assert store.http.headers["apikey"] == "service-key"  # type: ignore[attr-defined]


def test_run_queue_starts_again_only_if_time_ran_out_with_work_left(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    again: list[int] = []
    store = FakeStore(jobs=[Job(1, 1, PAPER)])
    assert app.run_queue(store, pipeline(store), lambda: again.append(1)) == ["ready"]
    assert again == []
    monkeypatch.setattr(app, "DRAIN_BUDGET_SECONDS", 0)
    store = FakeStore(jobs=[Job(1, 1, PAPER)])
    assert app.run_queue(store, pipeline(store), lambda: again.append(1)) == []
    assert again == [1]


@pytest.mark.parametrize(("jobs", "started"), [([], 0), ([Job(1, 1, PAPER)], 1)])
def test_the_backstop_starts_the_costly_worker_only_for_waiting_jobs(
    jobs: list[Job], started: int
) -> None:
    calls: list[int] = []
    app.start_if_waiting(FakeStore(jobs=list(jobs)), lambda: calls.append(1))
    assert len(calls) == started


def test_the_image_installs_exactly_what_the_lock_says() -> None:
    wanted = (ROOT / "worker" / "modal-requirements.txt").read_text().splitlines()
    for line in wanted:
        match = re.match(r"^([A-Za-z0-9_.\-]+)==([^ ;]+)", line)
        if match:
            name = match.group(1).lower()
            versions = {
                p["version"]
                for p in tomllib.loads((ROOT / "uv.lock").read_text())["package"]
                if p["name"] == name
            }
            assert match.group(2) in versions, line
    assert any(line.startswith("docling==") for line in wanted)
    for pinned in app.LIGHT_PACKAGES:
        name, version = pinned.split("==")
        assert LOCKED[name] == version


def test_nothing_heavy_is_imported_to_load_the_app() -> None:
    top = SOURCE.split("APP_NAME =")[0]
    assert "from litlens_worker.build" not in top.split("if TYPE_CHECKING:")[0]


@pytest.mark.parametrize("write", [False, True])
def test_the_metadata_run_writes_only_when_asked(
    write: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[bool] = []

    def refresh_all(*_args: object, write: bool) -> dict[str, dict[str, object]]:
        asked.append(write)
        return {"p": {"result": "filled", "fills": {}}}

    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "not-a-key")
    monkeypatch.setattr("litlens_worker.backfill.refresh_all", refresh_all)
    run = app.refresh_metadata.local
    assert (run(write=True) if write else run()) == {"p": {"result": "filled", "fills": {}}}
    assert asked == [write]


# ── the demo wrappers ───────────────────────────────────────────────────────────────────────
@pytest.fixture
def supabase_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "not-a-key")


@pytest.mark.usefixtures("supabase_env")
def test_the_demo_writer_uses_the_workers_service_key() -> None:
    http = app._demo_store().http  # pyright: ignore[reportPrivateUsage]
    assert str(http.base_url).rstrip("/") == "http://127.0.0.1:1"
    assert http.headers["Authorization"] == "Bearer not-a-key"


@pytest.mark.parametrize("again", [False, True])
def test_the_add_wrapper_passes_the_paper_to_the_writer(
    again: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[object, ...]] = []

    def add_paper(*args: object, again: bool) -> dict[str, object]:
        calls.append((*args, again))
        return {"problems": []}

    monkeypatch.setattr(app, "_pipeline", lambda: ("queue", "pipeline"))
    monkeypatch.setattr(app, "_demo_store", lambda: "demo")
    monkeypatch.setattr("litlens_worker.demo.add_paper", add_paper)
    run = app.add_demo_paper.local
    entry = {"arxiv_id": "2309.15217"}
    result = run(entry, b"pdf", again=True) if again else run(entry, b"pdf")  # type: ignore[arg-type]
    assert result == {"problems": []}
    assert calls == [("queue", "demo", "pipeline", entry, b"pdf", again)]


@pytest.mark.usefixtures("supabase_env")
def test_the_search_wrapper_embeds_with_the_same_client(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[object, ...]] = []

    def search(demo: object, embedder: object, questions: list[str], **sizes: int) -> list[object]:
        calls.append((demo, embedder, questions, sizes))
        return [{"question": "Why?"}]

    monkeypatch.setattr("litlens_worker.demo.search", search)
    assert app.demo_search.local(["Why?"], 10, 20, 60) == [{"question": "Why?"}]
    ((demo, embedder, questions, sizes),) = calls
    assert embedder.http is demo.http  # type: ignore[attr-defined]
    assert questions == ["Why?"]
    assert sizes == {"match_count": 10, "candidates": 20, "rrf_k": 60}


@pytest.mark.usefixtures("supabase_env")
def test_the_eval_questions_are_embedded_by_the_workers_embedder(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[list[str]] = []

    def embed(self: object, texts: list[str], on_progress: object) -> tuple[str, list[list[float]]]:
        asked.append(texts)
        return "gte-small", [[1.0], [2.0]]

    monkeypatch.setattr("litlens_worker.embedder.EdgeEmbedder.embed", embed)
    assert app.embed_questions.local(["Why?", "How?"]) == [[1.0], [2.0]]
    assert asked == [["Why?", "How?"]]


def test_the_publish_wrapper_publishes_what_it_was_given(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[object, object]] = []

    def publish(demo: object, answers: object) -> int:
        calls.append((demo, answers))
        return 2

    monkeypatch.setattr(app, "_demo_store", lambda: "demo")
    monkeypatch.setattr("litlens_worker.demo.publish", publish)
    assert app.publish_demo_answers.local(["a", "b"]) == 2  # type: ignore[list-item]
    assert calls == [("demo", ["a", "b"])]


def test_a_refused_publish_is_not_swallowed(monkeypatch: pytest.MonkeyPatch) -> None:
    from litlens_worker.demo import DemoRefusedError

    monkeypatch.setattr(app, "_demo_store", lambda: "demo")
    with pytest.raises(DemoRefusedError):
        app.publish_demo_answers.local(
            [{"question": "", "answer": [], "model": "", "prompt_version": "", "created_at": ""}]
        )


class Remote:
    """Stands in for the Modal function; each call returns the next result."""

    def __init__(self, problems: list[list[str]]) -> None:
        self.problems = problems
        self.sent: list[tuple[str, bytes, bool]] = []

    def remote(self, entry: dict[str, str], data: bytes, again: bool) -> dict[str, object]:
        self.sent.append((entry["arxiv_id"], data, again))
        return {"problems": self.problems[len(self.sent) - 1]}


LISTED = json.loads((ROOT / app.DEMO_MANIFEST).read_text())


@pytest.mark.parametrize("bad", [0, 2])
def test_demo_add_sends_every_listed_file_and_fails_if_any_has_a_problem(
    bad: int,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    for entry in LISTED:
        (tmp_path / f"{entry['arxiv_id']}{entry['version']}.pdf").write_bytes(
            entry["arxiv_id"].encode()
        )
    remote = Remote([["status is failed"]] * bad + [[]] * (len(LISTED) - bad))
    monkeypatch.setattr(app, "add_demo_paper", remote)
    run = app.demo_add.info.raw_f
    assert run
    if bad:
        with pytest.raises(SystemExit, match="2 demo papers have problems"):
            run(str(tmp_path), again=True)
    else:
        run(str(tmp_path), again=True)
    # A problem with one paper does not stop the others.
    assert remote.sent == [(e["arxiv_id"], e["arxiv_id"].encode(), True) for e in LISTED]
    assert capsys.readouterr().out.count("problems") == len(LISTED)

"""The Modal wrapper, without a Modal account."""

import re
import tomllib
from pathlib import Path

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


def test_the_web_endpoint_requires_modals_proxy_token_and_takes_no_input() -> None:
    assert '@modal.fastapi_endpoint(method="POST", requires_proxy_auth=True)\ndef wake()' in SOURCE
    assert SOURCE.count("fastapi_endpoint(") == 1  # and there is no other way in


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

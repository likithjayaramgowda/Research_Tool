"""Poking the worker: it must never fail an upload, leak a setting, or poke the wrong place."""

import logging
from collections.abc import Callable, Mapping
from typing import Any

import pytest
from fake_supabase import USER, FakeSupabase
from fastapi.testclient import TestClient

from app import wake
from app.main import app
from app.supabase import Reply

SETTINGS = {
    "WORKER_WAKE_URL": "https://example--wake.modal.run/",
    "WORKER_WAKE_KEY": "wk-key-value",
    "WORKER_WAKE_SECRET": "ws-secret-value",
}
PAPER = "33333333-3333-3333-3333-333333333333"


def test_all_three_settings_make_a_target() -> None:
    assert wake.load_target(SETTINGS) == wake.WakeTarget(
        "example--wake.modal.run", "/", "wk-key-value", "ws-secret-value"
    )


@pytest.mark.parametrize("missing", list(SETTINGS))
@pytest.mark.parametrize("value", [None, "", "  "])
def test_a_missing_or_empty_setting_means_no_poke(missing: str, value: str | None) -> None:
    environ = {k: v for k, v in SETTINGS.items() if k != missing}
    if value is not None:
        environ[missing] = value
    assert wake.load_target(environ) is None


@pytest.mark.parametrize("url", ["http://example.modal.run", "example.modal.run", "https:///x"])
def test_only_an_https_url_is_poked(url: str) -> None:
    assert wake.load_target({**SETTINGS, "WORKER_WAKE_URL": url}) is None


def test_the_request_carries_only_the_token_pair(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: dict[str, Any] = {}

    class Fake:
        status = 200

        def __init__(self, host: str, timeout: float) -> None:
            sent.update(host=host, timeout=timeout)

        def request(self, method: str, path: str, headers: dict[str, str]) -> None:
            sent.update(method=method, path=path, headers=headers)

        def getresponse(self) -> "Fake":
            return self

        def read(self) -> bytes:
            return b""

        def close(self) -> None:
            sent["closed"] = True

    monkeypatch.setattr(wake.http.client, "HTTPSConnection", Fake)
    target = wake.load_target(SETTINGS)
    assert target is not None
    assert wake.post(target) == 200
    assert sent["method"] == "POST" and sent["closed"] and sent["timeout"] == 5.0
    assert sent["headers"] == {
        "Modal-Key": "wk-key-value",
        "Modal-Secret": "ws-secret-value",
        "Content-Length": "0",
    }


@pytest.mark.parametrize(
    ("status", "result"),
    [
        (200, "woken"),
        (202, "woken"),
        (401, "failed"),
        (500, "failed"),
        (402, "paused"),
        (429, "paused"),
    ],
)
def test_poke_reports_how_it_went(status: int, result: str) -> None:
    assert wake.poke(SETTINGS, lambda _: status) == result


def test_a_failed_call_is_swallowed_and_says_nothing_secret(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def down(_: wake.WakeTarget) -> int:
        raise TimeoutError("ws-secret-value")

    with caplog.at_level(logging.WARNING):
        assert wake.poke(SETTINGS, down) == "failed"
        wake.poke(SETTINGS, lambda _: 401)
    assert "TimeoutError" in caplog.text and "401" in caplog.text
    for value in SETTINGS.values():
        assert value not in caplog.text


@pytest.mark.parametrize(
    ("status", "patched", "pokes"),
    [("uploading", [{"id": PAPER}], 1), ("uploading", [], 0), ("uploaded", [], 0)],
    ids=["this-request-made-the-step", "another-did", "already-done"],
)
def test_only_the_completing_request_pokes(
    supabase: FakeSupabase,
    monkeypatch: pytest.MonkeyPatch,
    status: str,
    patched: list[dict[str, str]],
    pokes: int,
) -> None:
    made: list[int] = []

    def poke(environ: object) -> wake.Poked:
        made.append(1)
        return "woken"

    monkeypatch.setattr(wake, "poke", poke)
    supabase.papers = [
        {"id": PAPER, "storage_path": f"{USER}/p.pdf", "status": status, "file_size_bytes": 5}
    ]
    supabase.patched = Reply(200, patched)
    response = TestClient(app).post(
        f"/api/v1/uploads/{PAPER}/complete", headers={"Authorization": "Bearer a.b.c"}
    )
    assert response.status_code == 200
    assert len(made) == pokes


@pytest.mark.parametrize(
    ("result", "paused"), [("woken", False), ("failed", False), ("paused", True)]
)
def test_the_answer_says_when_the_worker_is_paused(
    supabase: FakeSupabase, monkeypatch: pytest.MonkeyPatch, result: str, paused: bool
) -> None:

    def poke(environ: object) -> str:
        return result

    monkeypatch.setattr(wake, "poke", poke)
    supabase.papers = [
        {"id": PAPER, "storage_path": f"{USER}/p.pdf", "status": "uploading", "file_size_bytes": 5}
    ]
    supabase.patched = Reply(200, [{"id": PAPER}])
    response = TestClient(app).post(
        f"/api/v1/uploads/{PAPER}/complete", headers={"Authorization": "Bearer a.b.c"}
    )
    assert response.json()["worker_paused"] is paused


def test_a_taken_call_is_logged_so_a_200_can_be_seen(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="litlens.wake"):
        assert wake.poke(SETTINGS, lambda _: 200) == "woken"
    assert "wake answered 200" in caplog.text
    for value in SETTINGS.values():
        assert value not in caplog.text


@pytest.mark.parametrize(
    ("start", "job"), [(wake.start_cleanup, "daily"), (wake.start_deletion, "delete")]
)
def test_each_job_is_asked_for_by_name_and_nothing_else(
    start: Callable[[Mapping[str, str], Callable[[wake.WakeTarget], int]], wake.Poked], job: str
) -> None:
    sent: list[str] = []

    def send(target: wake.WakeTarget) -> int:
        sent.append(target.path)
        return 200

    assert start(SETTINGS, send) == "woken"
    assert sent == [f"/?{job}=true"]

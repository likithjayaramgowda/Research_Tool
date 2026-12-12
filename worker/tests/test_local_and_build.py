import json
from types import SimpleNamespace

import pytest

from litlens_worker import build, docling_parser, local
from litlens_worker.docling_parser import DoclingParser
from litlens_worker.local import NotLocalError, local_target
from litlens_worker.pdfium_parser import PdfiumParser


def status(url: str) -> str:
    return json.dumps({"API_URL": url, "SERVICE_ROLE_KEY": "local-key", "ANON_KEY": "a"})


@pytest.mark.parametrize("url", ["http://127.0.0.1:54321", "http://localhost:54321"])
def test_the_local_runner_accepts_this_machine(url: str) -> None:
    assert local_target(lambda: status(url)) == (url, "local-key")


@pytest.mark.parametrize("url", ["https://abc.supabase.co", "http://127.0.0.1.example.com", ""])
def test_the_local_runner_refuses_anything_else(url: str) -> None:
    with pytest.raises(NotLocalError):
        local_target(lambda: status(url))


def test_parser_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docling_parser, "available", lambda: True)
    first, second = build.parsers("auto", None)
    assert isinstance(first, DoclingParser) and isinstance(second, PdfiumParser)
    only, none = build.parsers("pdfium", None)
    assert isinstance(only, PdfiumParser) and none is None
    monkeypatch.setattr(docling_parser, "available", lambda: False)
    assert isinstance(build.parsers("auto", None)[0], PdfiumParser)
    with pytest.raises(RuntimeError):  # a broken image must not quietly parse with the fallback
        build.parsers("docling", None)


def test_a_built_pipeline_uses_chunker_v0_and_the_edge_function() -> None:
    store, pipeline = build.build_pipeline("http://127.0.0.1:1", "k", (PdfiumParser(), None))
    assert pipeline.chunker.version == "v0" and pipeline.store is store
    assert str(store.http.base_url) == "http://127.0.0.1:1"


@pytest.mark.parametrize("watching", [False, True])
def test_the_local_runner_finishes_requested_deletions(
    monkeypatch: pytest.MonkeyPatch, watching: bool
) -> None:
    done: list[str] = []

    class StopError(Exception):
        pass

    def run(_store: object) -> dict[str, int]:
        done.append("deleted")
        if watching:
            raise StopError  # --watch never ends by itself
        return {"accounts": 0}

    def target() -> tuple[str, str]:
        return "http://127.0.0.1:1", "key"

    def empty(*_args: object, **_kwargs: object) -> object:
        return SimpleNamespace(outcomes=[])

    def build(*_args: object) -> tuple[object, object]:
        return SimpleNamespace(http=None), None

    monkeypatch.setattr(local, "local_target", target)
    monkeypatch.setattr(local, "build_pipeline", build)
    monkeypatch.setattr(local, "delete_requested", run)
    monkeypatch.setattr(local, "drain", empty)
    if watching:
        with pytest.raises(StopError):
            local.main(["--watch", "--parser", "pdfium"])
    else:
        assert local.main(["--delete-accounts", "--parser", "pdfium"]) == 0
    assert done == ["deleted"]

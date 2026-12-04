import json

import pytest

from litlens_worker import build, docling_parser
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

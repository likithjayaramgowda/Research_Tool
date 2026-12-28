"""Putting a pipeline together from a Supabase URL and key; shared by Modal and local runs."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from litlens_core.chunking_v1 import ChunkerV1
from litlens_core.document import Parser
from litlens_worker import docling_parser
from litlens_worker.arxiv import ArxivClient
from litlens_worker.embedder import EdgeEmbedder
from litlens_worker.pdfium_parser import PdfiumParser
from litlens_worker.pipeline import Pipeline
from litlens_worker.store import SupabaseStore, client
from litlens_worker.tokens import count_tokens

ParserChoice = Literal["auto", "docling", "pdfium"]


def parsers(choice: ParserChoice, artifacts_path: str | None) -> tuple[Parser, Parser | None]:
    """The first-choice parser and its fallback.

    "auto" uses Docling where it is installed. "docling" insists on it, so a broken Modal image
    fails loudly instead of quietly parsing everything with the plainer fallback.
    """
    if choice == "pdfium" or (choice == "auto" and not docling_parser.available()):
        return PdfiumParser(), None
    if not docling_parser.available():
        raise RuntimeError("Docling was asked for and is not installed")
    return docling_parser.DoclingParser(artifacts_path), PdfiumParser()


def build_pipeline(
    url: str,
    service_key: str,
    chosen: tuple[Parser, Parser | None],
    after_update: Callable[[], None] = lambda: None,
) -> tuple[SupabaseStore, Pipeline]:
    http = client(url, service_key)
    store = SupabaseStore(http)
    first, second = chosen
    return store, Pipeline(
        store=store,
        parser=first,
        fallback=second,
        chunker=ChunkerV1(),
        count=count_tokens,
        embedder=EdgeEmbedder(http),
        arxiv=ArxivClient(),
        after_update=after_update,
    )

"""Finding papers (D44): one result shape, one interface for each source, and the rules that
decide what may be added. Pure code: nothing here makes a network call."""

from .cache import CACHE_SECONDS, dump, load, query_key, sign, source_link, verify
from .hosts import (
    PDF_HOSTS,
    check_hop,
    check_pdf_url,
    clean_host,
    is_arxiv_host,
    is_public_address,
    looks_like_pdf,
)
from .licence import ADDABLE, arxiv_licence, can_add, normalise_licence
from .merge import dedupe, mark_in_topic, title_key
from .types import PaperResult, Route, parse_result_id, result_id

__all__ = [
    "CACHE_SECONDS",
    "ADDABLE",
    "PDF_HOSTS",
    "PaperResult",
    "Route",
    "arxiv_licence",
    "can_add",
    "check_hop",
    "check_pdf_url",
    "clean_host",
    "is_arxiv_host",
    "dedupe",
    "dump",
    "load",
    "query_key",
    "sign",
    "source_link",
    "verify",
    "is_public_address",
    "looks_like_pdf",
    "mark_in_topic",
    "normalise_licence",
    "parse_result_id",
    "result_id",
    "title_key",
]

"""Authors, year and title from arXiv, for a paper that prints its own arXiv ID (D20).

arXiv is an official source, so what it says about a paper beats what we can work out from the
PDF's loose text. Two rules keep this safe:

* It can never fail a paper. Any trouble (arXiv down, slow, odd XML) means "no answer", and the
  paper goes on with what the PDF gave.
* It asks about one thing only: the ID the paper printed. No user, paper text or key is sent.

arXiv's API terms ask for no more than one request every three seconds; the worker makes one
request per paper, and papers are processed one after another per container.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

import httpx2

from litlens_core.document import Author, Block

log = logging.getLogger("litlens.worker")

API_URL = "https://export.arxiv.org/api/query"
#: The whole lookup, connecting and reading, may take this long; a paper never waits longer.
TIMEOUT_SECONDS = 15.0
#: A paper's text is never sent, and neither is anything about the user: only a name for us.
USER_AGENT = (
    "litlens-worker/0.1 (research paper reader; github.com/likithjayaramgowda/Research_Tool)"
)

# "arXiv:2309.15217v2 [cs.CL] 19 Sep 2023", and the pre-2007 form "arXiv:hep-th/9901001v1".
_NEW = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE | re.ASCII)
_OLD = re.compile(r"arXiv:\s?([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?", re.IGNORECASE | re.ASCII)
_ATOM = "{http://www.w3.org/2005/Atom}"


def find_arxiv_id(blocks: Sequence[Block]) -> str | None:
    """The arXiv ID the paper prints for itself on page one, if there is exactly one.

    Margin stamps count (they are what arXiv prints), and so does a line in the text. Two
    different IDs on page one (a paper that cites another) mean we do not know which is its own.
    """
    found: set[str] = set()
    for block in blocks:
        if not block.boxes or block.boxes[0].page != 1:
            continue
        for pattern in (_NEW, _OLD):
            found.update(m.group(1) for m in pattern.finditer(block.text))
    return found.pop() if len(found) == 1 else None


@dataclass(frozen=True)
class ArxivRecord:
    title: str | None
    authors: tuple[Author, ...]
    year: int | None


class ArxivLookup(Protocol):
    def lookup(self, arxiv_id: str) -> ArxivRecord | None: ...


def _split_name(full: str) -> Author | None:
    """ "Given Family" as arXiv lists it. The last word is the family name; a one-word name is
    all family name. Names with a multi-word family ("van der Berg") are split in the wrong
    place: we keep every word, but the given/family boundary is a guess for those."""
    words = full.split()
    if not words:
        return None
    return Author(family=words[-1], given=" ".join(words[:-1]), full=" ".join(words))


def parse_feed(xml: str) -> ArxivRecord | None:
    """The one entry in arXiv's Atom answer, or None if it is not a usable entry."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None
    entry = root.find(f"{_ATOM}entry")
    if entry is None:
        return None
    # An unknown ID comes back as an entry titled "Error".
    entry_id = entry.findtext(f"{_ATOM}id") or ""
    if "/api/errors" in entry_id:
        return None
    title = " ".join((entry.findtext(f"{_ATOM}title") or "").split()) or None
    authors = tuple(
        a
        for a in (
            _split_name(" ".join((n.text or "").split()))
            for n in entry.findall(f"{_ATOM}author/{_ATOM}name")
        )
        if a is not None
    )
    published = entry.findtext(f"{_ATOM}published") or ""
    # The date the first version appeared, as arXiv's own citation of the paper uses.
    year = int(published[:4]) if re.fullmatch(r"\d{4}-.*", published) else None
    if title is None and not authors and year is None:
        return None
    return ArxivRecord(title, authors, year)


@dataclass
class ArxivClient:
    """Asks arXiv's API. Never raises."""

    send: Callable[[str], str] | None = None

    def _get(self, arxiv_id: str) -> str:
        if self.send is not None:
            return self.send(arxiv_id)
        response = httpx2.get(
            API_URL,
            params={"id_list": arxiv_id, "max_results": "1"},
            headers={"User-Agent": USER_AGENT},
            timeout=httpx2.Timeout(TIMEOUT_SECONDS),
        )
        response.raise_for_status()
        return response.text

    def lookup(self, arxiv_id: str) -> ArxivRecord | None:
        try:
            return parse_feed(self._get(arxiv_id))
        except Exception as error:  # nothing about arXiv may fail a paper
            # The type only: an answer's text is not ours to log.
            log.info("arXiv lookup for %s gave no answer (%s)", arxiv_id, type(error).__name__)
            return None


class NoLookup:
    """Used where there is no network (tests, local runs): never knows anything."""

    def lookup(self, arxiv_id: str) -> ArxivRecord | None:
        return None

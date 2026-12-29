"""The worker flags bibliography passages that sit under another heading (slice 3.1)."""

from __future__ import annotations

from litlens_core.chunking import Chunk
from litlens_worker.pipeline import mark_bibliographies

ENTRIES = (
    "69-72 (2016). J de Wit, et al., Atmospheric reconnaissance of the habitable-zone planets "
    "orbiting TRAPPIST-1. Nat. Astron. 1, 1-7 (2017). LJ Garcia, et al., HST/WFC3 transmission "
    "spectroscopy of the cold rocky planet. Astron. Astrophys. 665, A1 (2022). R Hu, F Gaillard, "
    "Narrow Loophole for atmospheres. ApJ 886, 142 (2019). KJ Zahnle, The Cosmic Shoreline. "
    "Astrophys. J. 843, 122 (2017)."
)
PROSE = (
    "We find that the planet has a thick atmosphere, and we think that this is the first time "
    "that such a result has been seen for a planet of this size. The data are of high quality "
    "and the analysis was done with care, so that the result is robust to the choices we made."
)


def chunk(text: str, section: str | None, reference: bool = False) -> Chunk:
    return Chunk(0, section, "body", reference, text, 1, 1, ())


def test_a_bibliography_under_another_heading_is_flagged() -> None:
    (marked,) = mark_bibliographies([chunk(ENTRIES, "Summary and Future outlook")])
    assert marked.is_reference and marked.text == ENTRIES and marked.section is not None


def test_prose_and_already_flagged_passages_are_left_as_they_are() -> None:
    kept = chunk(PROSE, "Results")
    flagged = chunk(PROSE, "References", True)
    assert mark_bibliographies([kept, flagged]) == [kept, flagged]


def test_nothing_in_nothing_out() -> None:
    assert mark_bibliographies([]) == []

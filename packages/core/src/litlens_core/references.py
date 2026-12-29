"""Does a passage read as a bibliography? (slice 3.1, D43)

A paper's References heading marks most reference passages, but some papers print their
bibliography under another heading ("Summary and Future outlook", "Methods References", the last
section before the supplement) or none at all, and then those entries are stored, searched and
cited as if they were the paper's own words.

The check looks at what a bibliography is made of, not at where it sits: entries end in a volume,
page and year ("ApJ 886, 142 (2019)"), an arXiv number or a DOI, a journal abbreviation with a
volume, or "pp." and "Proceedings of". A passage is marked only when MOST of it is such entries
(most 20-word windows hold at least one) and it has few of the everyday words prose is full of.
Prose with many citations ("Brown et al., 2020") has none of these entry endings and is not
marked; a passage that is half prose and half bibliography is not marked either.
"""

from __future__ import annotations

import re

_YEAR = r"(?:19|20)\d\d[a-z]?"
#: What marks a bibliography entry. Author initials are NOT here: an author list is not a
#: bibliography.
_ENTRY = re.compile(
    "|".join(
        [
            # "886, 142 (2019)", "413-419 (2001)"
            rf"\b\d{{1,4}}\s*,\s*[A-Za-z]?\d{{1,6}}(?:\s*[-–]\s*[A-Za-z]?\d{{1,6}})?\s*\(\s*{_YEAR}\s*\)",
            rf"\(\s*{_YEAR}\s*\)\s*\.?\s*(?:arXiv|https?:|doi)",
            r"arXiv[:\s]*(?:\d{4}\.\d{4,5}|[a-z-]+/\d{7})",
            r"\bdoi\s*[:.]|doi\.org|https?://\S*doi",
            # a journal abbreviation followed by its volume
            r"\b(?:ApJ[LS]?|AJ|MNRAS|A&A|PASP|Nature|Science|Icarus|PNAS"
            r"|Phys\.? Rev\.?(?: [A-Z])?|Astron\.? Astrophys\.?|Astrophys\.? J\.?(?: [A-Z]\.?)?"
            r"|Nat\.? Astron\.?|Mon\.? Not\.?(?: R\.?)? Astron\.? Soc\.?"
            r"|Proc\.? Natl\.? Acad\.? Sci\.?|Publ\.? Astron\.? Soc\.? Pac\.?|Astron\.? J\.?"
            r"|Adv\.? Space Res\.?)\s+\d{1,4}\b(?!\s*(?:K|%))",
            r"\bpp?\.\s*\d+|\bVol\.\s*\d+|\bProceedings of\b|\bIn Proc\b",
            r"\bAdvances in Neural Information\b|\bAssociation for Computational Linguistics\b",
            r"\bCoRR\b|\bpreprint arXiv\b",
        ]
    )
)
_WORD = re.compile(r"[A-Za-z']+")
_COMMON = frozenset(
    [
        "the",
        "of",
        "and",
        "is",
        "are",
        "was",
        "were",
        "we",
        "that",
        "to",
        "in",
        "for",
        "a",
        "an",
        "with",
        "by",
        "as",
        "on",
        "this",
        "these",
        "it",
        "its",
        "be",
        "from",
        "which",
        "at",
        "or",
        "our",
        "can",
        "has",
        "have",
        "not",
        "than",
        "their",
        "there",
        "been",
        "also",
    ]
)

#: Shorter than this many words is never judged.
MIN_WORDS = 30
#: A window of this many words is "entries" if it holds one entry marker.
WINDOW_WORDS = 20
#: Marked only when MORE than half the windows are entries: "most of it".
MIN_ENTRY_SHARE = 0.55
#: ...and fewer than this share of the words are everyday words (prose has 0.3 to 0.4).
MAX_COMMON_SHARE = 0.25


def looks_like_references(text: str) -> bool:
    """Is most of this passage bibliography entries?"""
    words = text.split()
    if len(words) < MIN_WORDS:
        return False
    plain = _WORD.findall(text)
    if sum(w.lower() in _COMMON for w in plain) / max(len(plain), 1) >= MAX_COMMON_SHARE:
        return False
    windows = [words[i : i + WINDOW_WORDS] for i in range(0, len(words), WINDOW_WORDS)]
    entries = sum(1 for window in windows if _ENTRY.search(" ".join(window)))
    return entries / len(windows) >= MIN_ENTRY_SHARE

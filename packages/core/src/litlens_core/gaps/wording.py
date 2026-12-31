"""Wording LitLens never writes about the literature (slice 3.3).

LitLens has read a few passages of a few papers. It cannot know that nobody has studied
something, so no text it writes may say so. This is a code check, not a request to the model:
whatever the model writes, a sentence that makes such a claim is dropped.
"""

from __future__ import annotations

import re

_ABSENCE = re.compile(
    r"\b(?:no\s*one|nobody|none\s+(?:has|have)|no\s+(?:other\s+)?"
    r"(?:research|stud(?:y|ies)|work|papers?|literature|evidence|prior|existing|attempts?|"
    r"researchers?|authors?|one)\b)"
    r"|\b(?:never|not\s+(?:yet|ever)?)\s+(?:been\s+)?"
    r"(?:studied|explored|investigated|examined|addressed|researched|tried|done|attempted)\b"
    r"|\b(?:has|have|had)\s+(?:not|never|yet\s+to)\s+(?:been\s+)?"
    r"(?:studied|explored|investigated|examined|addressed|researched|tried|done|attempted)\b"
    r"|\b(?:un|under)(?:explored|studied|researched|investigated|addressed)\b"
    r"|\b(?:yet\s+to\s+be|remains?\s+(?:entirely\s+|completely\s+|largely\s+)?"
    r"(?:un)?(?:studied|explored|investigated|addressed))\b"
    r"|\b(?:the\s+)?first\s+(?:to|study|work|paper|attempt)\b"
    r"|\b(?:novel|new|real|clear|open|wide|big)\s+(?:research\s+)?gap\s+(?:in|exists|remains)\b"
    r"|\bgap\s+in\s+the\s+(?:literature|field|research)\b"
    r"|\b(?:literature|field|research)\s+(?:lacks?|has\s+not|does\s+not|is\s+missing)\b"
    r"|\bnothing\s+(?:has|is|exists)\b|\bno\s+known\b|\bdoes\s+not\s+exist\b"
    r"|\bhas\s+not\s+been\s+(?:done|studied|explored|looked)\b",
    re.IGNORECASE,
)


def claims_absence(text: str) -> bool:
    """Does this text say that nobody has studied something, or that no research exists?"""
    return _ABSENCE.search(" ".join(text.split())) is not None

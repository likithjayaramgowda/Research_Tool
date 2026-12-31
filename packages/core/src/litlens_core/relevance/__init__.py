"""Relevance of a paper to the student's topic (slice 3.2, R8)."""

from .check import (
    MAX_REASON_CHARS,
    CheckedPaper,
    KeptVerdict,
    PaperPassages,
    RelevanceProblem,
    check_relevance,
)
from .prompt import RELEVANCE
from .schema import LABEL_WORDS, MAX_PAPERS, STORED, Label, PaperVerdict, RelevanceReply

__all__ = [
    "LABEL_WORDS",
    "MAX_PAPERS",
    "MAX_REASON_CHARS",
    "RELEVANCE",
    "STORED",
    "CheckedPaper",
    "KeptVerdict",
    "Label",
    "PaperPassages",
    "PaperVerdict",
    "RelevanceProblem",
    "RelevanceReply",
    "check_relevance",
]

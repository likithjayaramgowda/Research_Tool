"""Answering a question from retrieved passages: the prompt, the settings, and the checks (R5)."""

from .prompt import ANSWER, Source, fit_sources, render_sources
from .settings import AnswerSettings
from .verify import (
    CheckedSentence,
    Outcome,
    Problem,
    Verification,
    check_sentence,
    decide,
    quote_in,
    split_sentences,
    verify,
)

__all__ = [
    "ANSWER",
    "AnswerSettings",
    "CheckedSentence",
    "Outcome",
    "Problem",
    "Source",
    "Verification",
    "check_sentence",
    "decide",
    "fit_sources",
    "quote_in",
    "render_sources",
    "split_sentences",
    "verify",
]

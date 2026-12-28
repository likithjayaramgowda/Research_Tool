"""Paper cards (slice 3.1): five cited fields per paper, made on request."""

from .check import CardProblem, CheckedCard, KeptSentence, check_card, number_in, numbers_in
from .prompt import CARD
from .schema import FIELDS, NOT_FOUND, CardFields, CardSentence

__all__ = [
    "CARD",
    "FIELDS",
    "NOT_FOUND",
    "CardFields",
    "CardProblem",
    "CardSentence",
    "CheckedCard",
    "KeptSentence",
    "check_card",
    "number_in",
    "numbers_in",
]

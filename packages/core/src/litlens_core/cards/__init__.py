"""Paper cards (slice 3.1): five cited fields per paper, made on request."""

from .check import CardProblem, CheckedCard, KeptSentence, check_card, number_in, numbers_in
from .prompt import CARD, CARD_V2
from .schema import FIELDS, LEFT_OUT, NOT_FOUND, CardFields, CardSentence
from .select import (
    LeadCandidate,
    appendix_chunk_ids,
    is_appendix_heading,
    is_limitation_heading,
    lead_chunk_id,
    limitation_chunk_ids,
    outside_appendices,
    reads_as_prose,
)
from .support import (
    SUPPORT,
    SupportItem,
    SupportReply,
    SupportVerdict,
    Taken,
    decide,
    items_of,
    render_items,
    sentence_id,
    take_out,
)

__all__ = [
    "CARD",
    "CARD_V2",
    "LEFT_OUT",
    "SUPPORT",
    "SupportItem",
    "SupportReply",
    "SupportVerdict",
    "Taken",
    "decide",
    "items_of",
    "render_items",
    "sentence_id",
    "take_out",
    "FIELDS",
    "NOT_FOUND",
    "CardFields",
    "LeadCandidate",
    "CardProblem",
    "CardSentence",
    "CheckedCard",
    "KeptSentence",
    "appendix_chunk_ids",
    "check_card",
    "is_appendix_heading",
    "is_limitation_heading",
    "lead_chunk_id",
    "limitation_chunk_ids",
    "number_in",
    "numbers_in",
    "outside_appendices",
    "reads_as_prose",
]

"""Research gaps (slice 3.3, R6a and R6b): what the authors state, and what LitLens suggests."""

from .check import (
    CheckedGaps,
    CheckedIdeas,
    GapProblem,
    IdeaProblem,
    KeptGap,
    KeptIdea,
    QuoteRef,
    check_ideas,
    check_stated_gaps,
)
from .prompt import IDEAS, STATED_GAPS
from .schema import (
    MAX_GAPS_PER_PAPER,
    MAX_IDEAS,
    MAX_LABEL_WORDS,
    MIN_PAPERS_FOR_IDEAS,
    MIN_PAPERS_PER_IDEA,
    Idea,
    IdeasReply,
    StatedGap,
    StatedGapsReply,
)
from .select import PHRASES, gap_chunk_ids, is_discussion_heading
from .wording import claims_absence

__all__ = [
    "IDEAS",
    "MAX_GAPS_PER_PAPER",
    "MAX_IDEAS",
    "MAX_LABEL_WORDS",
    "MIN_PAPERS_FOR_IDEAS",
    "MIN_PAPERS_PER_IDEA",
    "PHRASES",
    "STATED_GAPS",
    "CheckedGaps",
    "CheckedIdeas",
    "GapProblem",
    "Idea",
    "IdeaProblem",
    "IdeasReply",
    "KeptGap",
    "KeptIdea",
    "QuoteRef",
    "StatedGap",
    "StatedGapsReply",
    "check_ideas",
    "check_stated_gaps",
    "claims_absence",
    "gap_chunk_ids",
    "is_discussion_heading",
]

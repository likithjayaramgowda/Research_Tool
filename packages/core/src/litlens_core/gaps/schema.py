"""What the model returns for stated gaps and for suggested ideas (slice 3.3, R6a and R6b)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

#: The most stated gaps kept for one paper and the most ideas kept for one topic.
MAX_GAPS_PER_PAPER = 5
MAX_IDEAS = 5
#: A topic needs at least this many papers WITH stated gaps before ideas are asked for.
MIN_PAPERS_FOR_IDEAS = 3
#: An idea must rest on quotes from at least this many different papers.
MIN_PAPERS_PER_IDEA = 2
#: The plain label beside a quote is at most this many words.
MAX_LABEL_WORDS = 10


class StatedGap(BaseModel):
    """A short exact quote of something the authors say is limited, open or left for later, the
    number of the passage it is in, and a plain label of at most ten words."""

    model_config = ConfigDict(extra="forbid")

    quote: str
    source: int
    label: str


class StatedGapsReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gaps: list[StatedGap]


class Idea(BaseModel):
    """One suggested direction: one sentence, why it follows, and the quotes (by number) it rests
    on, from at least two different papers."""

    model_config = ConfigDict(extra="forbid")

    idea: str
    why: str
    quotes: list[int]


class IdeasReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ideas: list[Idea]

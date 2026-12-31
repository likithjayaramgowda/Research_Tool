"""What the model returns for a relevance check, as a schema it must match (slice 3.2, R8)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Label = Literal["relevant", "partly", "not_relevant"]

#: How the three labels are written for a reader. The word is always shown, never colour alone.
LABEL_WORDS: dict[str, str] = {
    "relevant": "Relevant",
    "partly": "Partly",
    "not_relevant": "Not relevant",
}

#: What the table stores (it spells the third value with a hyphen, as the first migration wrote it).
STORED: dict[str, str] = {
    "relevant": "relevant",
    "partly": "partly",
    "not_relevant": "not-relevant",
}

#: The most papers one call may judge (a call also has to stay inside Groq's 8K tokens a minute).
MAX_PAPERS = 4


class PaperVerdict(BaseModel):
    """One paper's label, one or two sentences of reason, and the passages the reason rests on."""

    model_config = ConfigDict(extra="forbid")

    #: The paper's number in the message ("Paper 1").
    paper: int
    label: Label
    reason: str
    sources: list[int]


class RelevanceReply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdicts: list[PaperVerdict]

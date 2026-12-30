"""What the model returns for a paper card, as a schema it must match (decision 5)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

Field = Literal["question", "method", "data", "findings", "limitations"]
#: The five fields of a card, in the order they are shown.
FIELDS: tuple[Field, ...] = ("question", "method", "data", "findings", "limitations")

#: What a field says when the passages did not support one.
NOT_FOUND = "Not found in the passages LitLens read."

#: What a field says when the model wrote something for it and no sentence could be confirmed (a
#: check removed it). Not the same as NOT_FOUND: this does not say the paper is silent.
LEFT_OUT = "Left out: LitLens could not confirm it in the passages."


class CardSentence(BaseModel):
    """One sentence of a field and the numbers of the passages it rests on."""

    model_config = ConfigDict(extra="forbid")

    text: str
    sources: list[int]


class CardFields(BaseModel):
    """Each field is null (the passages do not say) or one or two sentences."""

    model_config = ConfigDict(extra="forbid")

    question: list[CardSentence] | None
    method: list[CardSentence] | None
    data: list[CardSentence] | None
    findings: list[CardSentence] | None
    limitations: list[CardSentence] | None

    def sentences(self, name: Field) -> list[CardSentence]:
        return getattr(self, name) or []

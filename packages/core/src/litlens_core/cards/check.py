"""Deterministic checks of a card (decision 6). No model is involved.

Each sentence goes through the same checks as an answer's (a citation, a passage that was sent,
quoted words that match), and one more that only cards have: every number in the sentence must
appear, as written, in a passage the sentence cites. A sentence that fails is removed, and a field
with none left is empty. What is not checked, as for answers: that a cited passage truly supports
the claim.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from litlens_core.answer.verify import Problem, check_sentence, normalize, quoted_spans

from .schema import FIELDS, CardFields, CardSentence

CardProblem = Problem | Literal["number_not_in_source", "limitation_without_quote"]

#: A limitation must carry an exact quote (checked like any quote) of at least this many words.
MIN_QUOTE_WORDS = 3

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def _flat(text: str) -> str:
    """Text with thousands separators taken out, so "1,000" and "1000" are the same number."""
    return _THOUSANDS.sub("", normalize(text))


def numbers_in(sentence: str) -> list[str]:
    """The numbers a sentence writes, as written (thousands separators removed), without repeats."""
    found: list[str] = []
    for match in _NUMBER.finditer(_flat(sentence)):
        token = match.group(0).rstrip(".,")
        if token and token not in found:
            found.append(token)
    return found


def number_in(token: str, passage: str) -> bool:
    """Does the passage write this number as a whole number, not as part of a longer one?"""
    pattern = rf"(?<![\d.,]){re.escape(token)}(?!\d|[.,]\d)"
    return re.search(pattern, _flat(passage)) is not None


def has_real_quote(sentence: str) -> bool:
    """Does the sentence quote at least MIN_QUOTE_WORDS words in double quotation marks?"""
    spans, _balanced = quoted_spans(sentence)
    return any(len(span.split()) >= MIN_QUOTE_WORDS for span in spans)


def number_problem(text: str, cited: list[str]) -> bool:
    """True when some number of the sentence appears in none of the passages it cites."""
    return any(not any(number_in(n, p) for p in cited) for n in numbers_in(text))


@dataclass(frozen=True)
class KeptSentence:
    text: str
    #: Passage numbers, unique, in the order written.
    sources: tuple[int, ...]


@dataclass(frozen=True)
class CheckedCard:
    #: Field name to the sentences that passed; an empty tuple is an empty field.
    fields: dict[str, tuple[KeptSentence, ...]]
    #: How many sentences were removed, and why (one entry each).
    removed: tuple[CardProblem, ...]
    #: Fields the model wrote something for that no sentence survived the checks (a code check, or
    #: later the second reader). Not the same as a field the model left empty: a reader should
    #: not be told the paper is silent when LitLens only could not confirm what was written.
    left_out: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not any(self.fields.values())


def check_card(card: CardFields, sources: Mapping[int, str]) -> CheckedCard:
    """Check every sentence of every field against the passages that were sent."""
    kept: dict[str, tuple[KeptSentence, ...]] = {}
    removed: list[CardProblem] = []
    left_out: list[str] = []
    for name in FIELDS:
        passed: list[KeptSentence] = []
        for index, sentence in enumerate(card.sentences(name), start=1):
            problem, result = _check(index, sentence, sources, name)
            if problem is None and result is not None:
                passed.append(result)
            elif problem is not None:
                removed.append(problem)
        kept[name] = tuple(passed)
        if card.sentences(name) and not passed:
            left_out.append(name)
    return CheckedCard(kept, tuple(removed), tuple(left_out))


def _check(
    index: int, sentence: CardSentence, sources: Mapping[int, str], field: str = ""
) -> tuple[CardProblem | None, KeptSentence | None]:
    markers = "".join(f"[{n}]" for n in dict.fromkeys(sentence.sources))
    checked = check_sentence(index, f"{sentence.text.strip()} {markers}".strip(), sources)
    if checked.problem is not None:
        return checked.problem, None
    if not checked.text:
        return "no_citation", None
    if field == "limitations" and not has_real_quote(checked.text):
        return "limitation_without_quote", None
    if number_problem(checked.text, [sources[n] for n in checked.citations]):
        return "number_not_in_source", None
    return None, KeptSentence(checked.text, checked.citations)

"""Deterministic checks of stated gaps and of suggested ideas (slice 3.3). No model is involved.

Stated gaps show the authors' own words, so what matters is that the quote is exact and that it
is a gap and not a result. The label is the only other AI wording, so it is short and plain.

Ideas are LitLens's own suggestions, so they are held to more: they must rest on quotes that were
checked, from at least two different papers (counted by code, not taken from the model), say
nothing about what nobody has studied, and carry no quotation marks or numbers of their own.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from litlens_core.answer.verify import quote_in, quoted_spans
from litlens_core.cards.check import number_problem

from .schema import (
    MAX_GAPS_PER_PAPER,
    MAX_IDEAS,
    MAX_LABEL_WORDS,
    MIN_PAPERS_PER_IDEA,
    Idea,
    StatedGap,
)
from .wording import claims_absence

GapProblem = Literal[
    "unknown_source",
    "quote_has_quotes",
    "quote_size",
    "quote_not_found",
    "reports_a_result",
    "label_size",
    "label_has_number",
    "claims_absence",
    "repeat",
]
IdeaProblem = Literal[
    "empty",
    "too_long",
    "no_quotes",
    "unknown_quote",
    "one_paper",
    "claims_absence",
    "has_quotation_marks",
    "number_not_in_quotes",
]

MIN_QUOTE_WORDS, MAX_QUOTE_WORDS, MAX_QUOTE_CHARS = 6, 40, 350
MAX_IDEA_CHARS = 300

#: Words that mark a limitation, an open question or work for later. A quote with none of them
#: only reports something and is not a gap.
_CUE = re.compile(
    r"\b(?:limit\w*|future|further|remain\w*|unexplored|beyond\s+(?:the\s+)?scope|open\s+"
    r"(?:question|problem|challenge)s?|left\s+(?:for|to|as)|leave\w*|we\s+(?:plan|intend|hope|"
    r"will|leave)|would\s+be\s+(?:interesting|useful|valuable|worthwhile)|could\s+be\s+"
    r"(?:extended|improved|explored|applied)|cannot|can\s?not|lack\w*|only\s+(?:a|one|two|three|"
    r"few|english|short)|restrict\w*|constraint\w*|shortcoming\w*|weakness\w*|caveat\w*|bias\w*"
    r"|not\s+(?:been\s+)?(?:explor|investigat|address|studi|consider|evaluat|cover|test|"
    r"generali[sz])\w*|(?:do|does|did)\s+not\s+(?:generali[sz]e|account|cover|handle|consider)"
    r"|threat\w*|assum\w*|unclear|uncertain\w*|challeng\w*)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class KeptGap:
    quote: str
    label: str
    #: The passage number the quote is in.
    source: int


@dataclass(frozen=True)
class CheckedGaps:
    kept: tuple[KeptGap, ...]
    #: One entry for each gap that was dropped, and why.
    removed: tuple[GapProblem, ...]


def _plain(text: str) -> str:
    return " ".join(text.split())


def check_stated_gaps(gaps: Sequence[StatedGap], sources: Mapping[int, str]) -> CheckedGaps:
    """Each gap against the passages that were sent for this paper. At most five are kept."""
    kept: list[KeptGap] = []
    removed: list[GapProblem] = []
    seen: set[str] = set()
    for gap in gaps:
        problem = _gap_problem(gap, sources, seen)
        if problem is not None:
            removed.append(problem)
        elif len(kept) < MAX_GAPS_PER_PAPER:
            quote = _plain(gap.quote)
            seen.add(quote.casefold())
            kept.append(KeptGap(quote, _plain(gap.label), gap.source))
    return CheckedGaps(tuple(kept), tuple(removed))


def _gap_problem(gap: StatedGap, sources: Mapping[int, str], seen: set[str]) -> GapProblem | None:
    text = sources.get(gap.source)
    if text is None:
        return "unknown_source"
    quote = _plain(gap.quote)
    if '"' in quote or "“" in quote or "”" in quote:
        return "quote_has_quotes"
    words = len(quote.split())
    if not MIN_QUOTE_WORDS <= words <= MAX_QUOTE_WORDS or len(quote) > MAX_QUOTE_CHARS:
        return "quote_size"
    if not quote_in(quote, text):
        return "quote_not_found"
    if quote.casefold() in seen:
        return "repeat"
    if _CUE.search(quote) is None:
        return "reports_a_result"
    label = _plain(gap.label)
    if not label or len(label.split()) > MAX_LABEL_WORDS:
        return "label_size"
    if number_problem(label, [quote]):
        return "label_has_number"
    if claims_absence(label):
        return "claims_absence"
    return None


@dataclass(frozen=True)
class QuoteRef:
    """A checked quote offered to the ideas call: which paper it is from, and its words."""

    paper_id: str
    text: str


@dataclass(frozen=True)
class KeptIdea:
    idea: str
    why: str
    #: Quote numbers, unique, in the order written.
    quotes: tuple[int, ...]


@dataclass(frozen=True)
class CheckedIdeas:
    kept: tuple[KeptIdea, ...]
    removed: tuple[IdeaProblem, ...]


def check_ideas(ideas: Sequence[Idea], quotes: Mapping[int, QuoteRef]) -> CheckedIdeas:
    """Each idea against the quotes that were sent. Code, not the model, counts the papers."""
    kept: list[KeptIdea] = []
    removed: list[IdeaProblem] = []
    for idea in ideas:
        problem, result = _idea_problem(idea, quotes)
        if result is not None and len(kept) < MAX_IDEAS:
            kept.append(result)
        elif problem is not None:
            removed.append(problem)
    return CheckedIdeas(tuple(kept), tuple(removed))


def _idea_problem(
    idea: Idea, quotes: Mapping[int, QuoteRef]
) -> tuple[IdeaProblem | None, KeptIdea | None]:
    text, why = _plain(idea.idea), _plain(idea.why)
    if not text or not why:
        return "empty", None
    if len(text) > MAX_IDEA_CHARS or len(why) > MAX_IDEA_CHARS:
        return "too_long", None
    cited = tuple(dict.fromkeys(idea.quotes))
    if not cited:
        return "no_quotes", None
    if any(n not in quotes for n in cited):
        return "unknown_quote", None
    if len({quotes[n].paper_id for n in cited}) < MIN_PAPERS_PER_IDEA:
        return "one_paper", None
    both = f"{text} {why}"
    if quoted_spans(both)[0] or any(c in both for c in '"“”'):
        return "has_quotation_marks", None
    if claims_absence(both):
        return "claims_absence", None
    if number_problem(both, [quotes[n].text for n in cited]):
        return "number_not_in_quotes", None
    return None, KeptIdea(text, why, cited)

"""Deterministic checks of a relevance verdict (slice 3.2). No model is involved.

Each paper in a call is judged on its own passages. The checks, and the verdict is dropped (the
paper stays "not checked", and an earlier verdict is left as it was) if any one fails:

* the model gave exactly one verdict for the paper;
* the reason cites at least one passage, every cited passage was sent, and **every one of them
  belongs to this paper** (a passage of another paper in the same call is `wrong_paper`);
* the reason's quotes are in the passages it cites and its numbers are in them too;
* a "not relevant" reason says only that the passages read show no link: it must not claim the
  whole paper has none (`overclaim`), because only a few passages were read.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from litlens_core.answer.verify import check_sentence
from litlens_core.cards.check import number_problem

from .schema import PaperVerdict, RelevanceReply

RelevanceProblem = Literal[
    "missing",
    "duplicate",
    "unknown_label",
    "empty_reason",
    "too_long",
    "no_citation",
    "unknown_source",
    "wrong_paper",
    "unbalanced_quote",
    "quote_not_found",
    "number_not_in_source",
    "overclaim",
]

#: A reason is one or two short sentences.
MAX_REASON_CHARS = 400

#: Wording that says something about the whole paper. A few passages were read, so a reason may
#: only say what those passages show.
_OVERCLAIM = re.compile(
    r"\b(?:the|this)\s+(?:paper|study|work|article|manuscript)\s+"
    r"(?:does\s+not|doesn't|never|has\s+no|is\s+not\s+(?:about|related|relevant)|is\s+unrelated|"
    r"is\s+irrelevant|contains?\s+no|says\s+nothing|lacks)\b"
    r"|\b(?:entire|whole|overall)\s+(?:paper|study|work|article)\b"
    r"|\b(?:unrelated|irrelevant|off[- ]topic)\b"
    r"|\bnothing\s+(?:in|about|on)\s+(?:the|this)\s+(?:paper|study|work)\b"
    r"|\banywhere\s+in\s+the\b|\bno\s+(?:link|connection|relation|relevance)\s+(?:at\s+all|to)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class PaperPassages:
    """One paper of a call: its number in the message and the passages sent for it."""

    number: int
    #: Passage number (numbered across the whole call) to its text.
    sources: Mapping[int, str]


@dataclass(frozen=True)
class KeptVerdict:
    label: str
    reason: str
    #: Passage numbers, unique, in the order written.
    sources: tuple[int, ...]


@dataclass(frozen=True)
class CheckedPaper:
    number: int
    verdict: KeptVerdict | None
    problem: RelevanceProblem | None


def check_relevance(reply: RelevanceReply, papers: Sequence[PaperPassages]) -> list[CheckedPaper]:
    """One result per paper, in the order given."""
    everything = {n: t for p in papers for n, t in p.sources.items()}
    by_paper: dict[int, list[PaperVerdict]] = {}
    for verdict in reply.verdicts:
        by_paper.setdefault(verdict.paper, []).append(verdict)
    out: list[CheckedPaper] = []
    for paper in papers:
        found = by_paper.get(paper.number, [])
        if not found:
            out.append(CheckedPaper(paper.number, None, "missing"))
        elif len(found) > 1:
            out.append(CheckedPaper(paper.number, None, "duplicate"))
        else:
            out.append(_check_one(paper, found[0], everything))
    return out


def _check_one(
    paper: PaperPassages, verdict: PaperVerdict, everything: Mapping[int, str]
) -> CheckedPaper:
    def no(problem: RelevanceProblem) -> CheckedPaper:
        return CheckedPaper(paper.number, None, problem)

    reason = " ".join(verdict.reason.split())
    if not reason:
        return no("empty_reason")
    if len(reason) > MAX_REASON_CHARS:
        return no("too_long")
    cited = tuple(dict.fromkeys(verdict.sources))
    if not cited:
        return no("no_citation")
    if any(n not in everything for n in cited):
        return no("unknown_source")
    # The check that matters most in a call that judges several papers at once.
    if any(n not in paper.sources for n in cited):
        return no("wrong_paper")
    markers = "".join(f"[{n}]" for n in cited)
    checked = check_sentence(1, f"{reason} {markers}", paper.sources)
    if checked.problem is not None:
        return no(cast("RelevanceProblem", checked.problem))
    if number_problem(checked.text, [paper.sources[n] for n in cited]):
        return no("number_not_in_source")
    if verdict.label == "not_relevant" and _OVERCLAIM.search(checked.text):
        return no("overclaim")
    return CheckedPaper(paper.number, KeptVerdict(verdict.label, checked.text, cited), None)

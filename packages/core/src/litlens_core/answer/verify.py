"""Deterministic answer checks (R5: every claim is checkable). No model is involved.

A model's answer is untrusted text. Before any of it is shown with a citation, each sentence is
checked against the sources that were actually sent:

1. it carries at least one citation (no exceptions: there is no uncited sentence);
2. every number it cites is a source that was sent (the model cannot cite what it never saw);
3. every quoted span appears, word for word, in a source the sentence cites.

A sentence that fails is not shown as cited. `decide` says whether what is left is still an answer.

What this does NOT check, on purpose and honestly: that a cited passage really supports the claim.
A model can cite a real passage that says something else. Catching that needs a judge (an LLM or an
entailment model) and is measured by the faithfulness evals in slice 2.5, not guaranteed here.

Not covered. Saying "this is missing" is not a claim, so it is not a sentence of the answer at
all. The prompt asks for it on its own final line, "NOT COVERED: ...", and it is parsed into a
separate field (`Verification.not_covered`), shown apart from the answer and never with a citation
chip. It is only ever about the passages that were sent: a top-10 search can show that something is
in the papers, never that it is not (D35). Nothing in the body of the answer may go without a
citation, so there is no sentence that can carry an unchecked claim past this checker.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

Problem = Literal["no_citation", "unknown_source", "quote_not_found", "unbalanced_quote"]
Outcome = Literal["answered", "not_covered", "unverified"]

#: Refuse (rather than show a remnant) when more than this share of the sentences failed.
MAX_FAILED_SHARE = 0.5

# "[2]", "[2,3]" and "[2, 3]". Separate markers ("[1][3]") are separate matches.
_CITATION = re.compile(r"\[(\d{1,3}(?:\s*,\s*\d{1,3})*)\]")
_MARKERS = r"(?:\s*\[\d{1,3}(?:\s*,\s*\d{1,3})*\])*"
_BULLET = re.compile(r"^\s*(?:[-*•]|\d{1,2}[.)])\s+")
_ABBREVIATIONS = frozenset(
    {"al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "vs", "cf", "approx", "dr", "mr", "mrs"}
    | {"ms", "no", "nos", "sec", "secs", "tab", "ref", "refs", "ca", "resp"}
)
# The line a model writes when the papers do not cover (part of) the question.
NOT_COVERED_TAG = "NOT COVERED:"
# The tag, however the model dresses it up, because a raw one must never reach the reader. At the
# start of a line in any case; anywhere else only in capitals, so a claim that happens to say
# "...is not covered: ..." is not mistaken for it. Markdown stars and a missing colon count too.
_NOT_COVERED = re.compile(
    r"(?i:^[ \t]*(?:[-*•#>_]+[ \t]*)?not[ \t]+covered[ \t]*[*_]*[ \t]*:[*_]*)[ \t]*"
    r"|(?<![A-Za-z])[*_]{0,2}NOT[ \t]+COVERED[ \t]*[*_]{0,2}[ \t]*:[*_]{0,2}[ \t]*"
    r"|^[ \t*_#]*NOT COVERED[ \t*_]*$",
    re.MULTILINE,
)
#: One short phrase naming what is missing. Longer than this and it could be an answer: dropped.
NOT_COVERED_MAX_CHARS = 150
# Some models write citations in full-width or lenticular brackets: 【8】, ［8］, and gpt-oss adds
# line references (【8†L3-L7】). The number is checked exactly like [8]; the rest is thrown away.
_ALT_BRACKETS = re.compile(r"[【［]\s*(\d{1,3}(?:\s*[,，]\s*\d{1,3})*)\s*(?:†[^】］\n]*)?[】］]")
# A marker cut off at the very end of a sentence (a reply that hit its length limit).
_CUT_MARKER = re.compile(r"\s*[【［]\s*\d[^】］]{0,20}$")
_STRAIGHT_QUOTED = re.compile(r'"([^"]*)"')
_CURLY_QUOTED = re.compile(r"“([^”]*)”")


@dataclass(frozen=True)
class CheckedSentence:
    index: int
    #: The sentence as the reader sees it: the citation markers are taken out.
    text: str
    #: Source numbers, as the model wrote them: unique, in the order first written.
    citations: tuple[int, ...]
    #: None when the sentence passed every check.
    problem: Problem | None

    @property
    def ok(self) -> bool:
        return self.problem is None


@dataclass(frozen=True)
class Verification:
    sentences: tuple[CheckedSentence, ...]
    #: What the model said was missing from the passages, or None. Never a claim, never cited.
    not_covered: str | None = None

    @property
    def kept(self) -> tuple[CheckedSentence, ...]:
        return tuple(s for s in self.sentences if s.ok)

    @property
    def removed(self) -> tuple[CheckedSentence, ...]:
        return tuple(s for s in self.sentences if not s.ok)

    @property
    def cited_numbers(self) -> tuple[int, ...]:
        """Source numbers cited by sentences that passed, in order of first use."""
        seen: list[int] = []
        for sentence in self.kept:
            for number in sentence.citations:
                if number not in seen:
                    seen.append(number)
        return tuple(seen)


# ── sentences ───────────────────────────────────────────────────────────────────────────────
def split_sentences(text: str) -> list[str]:
    """The answer cut into sentences, citation markers still attached to the sentence they follow.

    A marker after the full stop ("... errors. [2]") belongs to the sentence before it. A full stop
    does not end a sentence inside a number ("0.85"), after a known abbreviation ("et al.", "Fig.")
    or when a lower-case word follows. Line breaks always end one, and list bullets are dropped.
    """
    sentences: list[str] = []
    for line in text.splitlines():
        line = _BULLET.sub("", line).strip()
        if line:
            sentences.extend(_split_line(line))
    return sentences


def _split_line(line: str) -> list[str]:
    ends = re.compile(rf"[.!?]+[\"”')\]]*{_MARKERS}(?=\s|$)")
    out: list[str] = []
    start = 0
    for match in ends.finditer(line):
        before = line[start : match.start()]
        word = re.search(r"([A-Za-z.]+)$", before)
        following = line[match.end() :].lstrip()
        if (
            line[match.start()] == "."
            and word is not None
            and word.group(1).lower().rstrip(".") in _ABBREVIATIONS
        ):
            continue
        if following and following[0].islower():
            continue
        out.append(line[start : match.end()].strip())
        start = match.end()
    rest = line[start:].strip()
    if rest:
        out.append(rest)
    return out


def _clean(sentence: str) -> str:
    """The sentence without its markers, and without the gap they leave before punctuation."""
    text = _CUT_MARKER.sub("", _CITATION.sub("", sentence))
    text = re.sub(r"\s+([.,;:!?])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def _numbers(sentence: str) -> tuple[int, ...]:
    found: list[int] = []
    for match in _CITATION.finditer(sentence):
        for part in match.group(1).split(","):
            number = int(part)
            if number not in found:
                found.append(number)
    return tuple(found)


# ── quotes ──────────────────────────────────────────────────────────────────────────────────
_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_QUOTES = {
    **dict.fromkeys(map(ord, "‘’‚‛′"), "'"),
    **dict.fromkeys(map(ord, "“”„‟″"), '"'),
}


def normalize(text: str) -> str:
    """Text as compared when checking a quote: a quote may differ from its source only in the ways
    PDF extraction and typing differ (case, spacing, ligatures, which dash or apostrophe)."""
    text = unicodedata.normalize("NFKC", text).replace("­", "")
    text = text.translate(_DASHES).translate(_QUOTES).casefold()
    return re.sub(r"\s+", " ", text).strip()


def _squash(text: str) -> str:
    """normalize() with spaces and hyphens removed: forgives a word that the PDF hyphenated and
    broke across lines ("evalu- ation") without letting different words match."""
    return normalize(text).replace(" ", "").replace("-", "")


def quoted_spans(sentence: str) -> tuple[list[str], bool]:
    """The words inside double quotation marks, and whether the quotation marks were balanced."""
    straight = _STRAIGHT_QUOTED.findall(sentence)
    curly = _CURLY_QUOTED.findall(sentence)
    balanced = sentence.count('"') % 2 == 0 and sentence.count("“") == sentence.count("”")
    return [*straight, *curly], balanced


def _parts(span: str) -> list[str]:
    """A quote with an ellipsis is checked piece by piece: each piece, in order."""
    return [p.strip(" ,;:.") for p in re.split(r"…|\.{3}", span) if p.strip(" ,;:.")]


def quote_in(span: str, source_text: str) -> bool:
    """Is every piece of the quote in the source, word for word and in the order quoted?"""
    pieces = _parts(span)
    if not pieces:
        return False
    for compare in (normalize, _squash):
        haystack = compare(source_text)
        position = 0
        for piece in pieces:
            needle = compare(piece)
            found = haystack.find(needle, position) if needle else -1
            if found < 0:
                break
            position = found + len(needle)
        else:
            return True
    return False


# ── the checks ──────────────────────────────────────────────────────────────────────────────
def check_sentence(index: int, raw: str, sources: Mapping[int, str]) -> CheckedSentence:
    """One sentence against the sources that were sent (`number -> passage text`)."""
    numbers = _numbers(raw)
    text = _clean(raw)

    def result(problem: Problem | None) -> CheckedSentence:
        return CheckedSentence(index, text, numbers, problem)

    if not numbers:
        return result("no_citation")
    if any(number not in sources for number in numbers):
        return result("unknown_source")
    spans, balanced = quoted_spans(raw)
    if not balanced:
        return result("unbalanced_quote")
    for span in spans:
        if not any(quote_in(span, sources[number]) for number in numbers):
            return result("quote_not_found")
    return result(None)


def split_not_covered(text: str) -> tuple[str, str | None]:
    """The answer's body, and what follows its "NOT COVERED:" tag.

    None if there is no tag, or the note is unusable; "" if the tag has nothing after it (the model
    said "not covered" and did not say what: that still counts as saying it).

    The note is a short phrase naming what is missing. It is dropped, never shown, if it is too
    long, quotes anything or carries a citation marker: any of those means it is making claims.
    """
    found = _NOT_COVERED.search(text)
    if found is None:
        return text, None
    # A second tag inside the note is removed too, so no raw tag is ever shown.
    body = text[: found.start()]
    note = " ".join(_NOT_COVERED.sub(" ", text[found.end() :]).split())
    if len(note) > NOT_COVERED_MAX_CHARS:
        return body, None
    if _CITATION.search(note) or any(mark in note for mark in '"“”【】［］'):
        return body, None
    return body, note


def verify(answer_text: str, sources: Mapping[int, str]) -> Verification:
    """Check every sentence of a model's answer against the sources it was given."""
    body, note = split_not_covered(
        _ALT_BRACKETS.sub(lambda m: f"[{m.group(1).replace('，', ',')}]", answer_text)
    )
    return Verification(
        tuple(
            check_sentence(index, raw, sources)
            for index, raw in enumerate(split_sentences(body), start=1)
        ),
        note,
    )


def decide(verification: Verification) -> Outcome:
    """Is what survived still an answer?

    Failed sentences are removed (they were never shown as cited). What is left is shown only if
    at least one cited claim survived and no more than half the sentences were lost: past that,
    the part that survived is a fragment of a reply the checker mostly could not stand behind,
    and a plain refusal is more honest.

    A reply with no sentences at all, only a "NOT COVERED" line, is "not_covered": the model
    looked and said the papers do not say. That is an answer to the question, not a failure.
    """
    total = len(verification.sentences)
    if total == 0:
        return "not_covered" if verification.not_covered is not None else "unverified"
    if not verification.kept:
        return "unverified"
    if len(verification.removed) / total > MAX_FAILED_SHARE:
        return "unverified"
    return "answered"

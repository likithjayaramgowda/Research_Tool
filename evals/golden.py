"""Read the golden set from its Markdown file (docs/eval/golden.md).

The Markdown is the only copy: the reviewer edits it, and the harness reads what they edited.
Each question is a `### A01 · why` heading followed by `**Question:**`, and for answerable ones a
`**Reference answer:**` and one or more `**Gold:** <paper>, p. N` blocks quoting the passage.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "docs" / "eval" / "golden.md"

#: Paper key -> the short name the web app inserts for an @-mention (lib/citation.ts, mentionName).
SHORT_NAMES = {
    "selfcheckgpt": "SelfCheckGPT",
    "ragas": "Ragas",
    "robust": "Making Retrieval-Augmented Language Models Robust",
    "selfrag": "Self-RAG",
    "ares": "ARES",
    "densex": "Dense X Retrieval",
    "failures": "Seven Failure Points",
    "evalgen": "Who Validates the Validators?",
    "ragbench": "RAGBench",
    "ragchecker": "RAGChecker",
}

#: What the golden file may write after an "@" -> paper key. Includes the two names the app used
#: while it cut titles at 32 characters.
MENTION_NAMES = {
    **{name: key for key, name in SHORT_NAMES.items()},
    "Making Retrieval-Augmented": "robust",
    "Seven Failure Points When": "failures",
}

#: arXiv id -> the paper key the golden file uses.
PAPER_KEYS = {
    "2303.08896": "selfcheckgpt",
    "2309.15217": "ragas",
    "2310.01558": "robust",
    "2310.11511": "selfrag",
    "2311.09476": "ares",
    "2312.06648": "densex",
    "2401.05856": "failures",
    "2404.12272": "evalgen",
    "2407.11005": "ragbench",
    "2408.08067": "ragchecker",
}

#: The only questions that may be run before a person has signed the set off: one single-paper,
#: one number, one comparison, one near-miss and one false premise.
BEFORE_SIGN_OFF = ("A01", "A13", "A33", "U01", "U15")

_HEADING = re.compile(r"^### ([AU]\d\d) · ([a-z-]+)\s*$", re.MULTILINE)
_GOLD = re.compile(
    r"^\*\*Gold:\*\* (\w+), pp?\. (\d+)(?:-(\d+))?\s*\n\n((?:^>.*\n?)+)", re.MULTILINE
)


@dataclass(frozen=True)
class Gold:
    paper: str
    page_start: int
    page_end: int
    text: str


@dataclass(frozen=True)
class Item:
    id: str
    #: what, how, numbers, why, comparison; or near-miss, off-topic, false-premise.
    kind: str
    #: As written in the file, with any @Name.
    written: str
    reference: str | None
    golds: tuple[Gold, ...]
    #: For an unanswerable question, the "Why unanswerable" line.
    why: str | None = None

    @property
    def answerable(self) -> bool:
        return self.id.startswith("A")

    @property
    def question(self) -> str:
        """What the app would send: choosing a paper replaces "@..." with its short name."""
        longest_first = sorted(MENTION_NAMES, key=len, reverse=True)
        pattern = "@(" + "|".join(map(re.escape, longest_first)) + ")"
        return re.sub(pattern, lambda m: SHORT_NAMES[MENTION_NAMES[m.group(1)]], self.written)

    @property
    def mentions(self) -> tuple[str, ...]:
        """The paper keys named with @, in the order they appear."""
        found: dict[str, int] = {}
        for name, key in MENTION_NAMES.items():
            if (at := self.written.find(f"@{name}")) >= 0:
                found[key] = at
        return tuple(sorted(found, key=found.__getitem__))


@dataclass(frozen=True)
class GoldenSet:
    items: tuple[Item, ...]
    drafted_by: str
    reviewed_by: str
    signed_off: str
    #: Changes whenever any question, answer or passage does, so results name what they measured.
    fingerprint: str
    #: The ids published numbers come from. Nothing is tuned on these.
    report_half: tuple[str, ...] = ()

    @property
    def approved(self) -> bool:
        """Has a person both reviewed it and signed it off?"""
        return all(v and v.lower() != "pending" for v in (self.reviewed_by, self.signed_off))


def _field(block: str, name: str) -> str | None:
    found = re.search(rf"^\*\*{name}:\*\* (.+)$", block, re.MULTILINE)
    return found.group(1).strip() if found else None


def _header(text: str, name: str) -> str:
    found = re.search(rf"^- \*\*{name}:\*\*(.*)$", text, re.MULTILINE)
    return found.group(1).strip() if found else ""


def parse(text: str) -> GoldenSet:
    """Every question in the file. Raises ValueError for one that is incomplete."""
    headings = list(_HEADING.finditer(text))
    items: list[Item] = []
    for position, heading in enumerate(headings):
        end = headings[position + 1].start() if position + 1 < len(headings) else len(text)
        block = text[heading.end() : end]
        item_id, kind = heading.group(1), heading.group(2)
        question = _field(block, "Question")
        if question is None:
            raise ValueError(f"{item_id} has no question")
        golds = tuple(
            Gold(
                paper=m.group(1),
                page_start=int(m.group(2)),
                page_end=int(m.group(3) or m.group(2)),
                text="\n".join(
                    line.removeprefix(">").removeprefix(" ")
                    for line in m.group(4).rstrip().split("\n")
                ),
            )
            for m in _GOLD.finditer(block)
        )
        reference = _field(block, "Reference answer")
        if item_id.startswith("A") and (not golds or reference is None):
            raise ValueError(f"{item_id} needs a reference answer and a gold passage")
        why = _field(block, "Why unanswerable")
        items.append(Item(item_id, kind, question, reference, golds, why))
    ids = [i.id for i in items]
    if len(ids) != len(set(ids)):
        raise ValueError("two questions share an id")
    report_half = tuple(i.strip() for i in _header(text, "Report half").split(",") if i.strip())
    if unknown := [i for i in report_half if i not in ids]:
        raise ValueError(f"the report half names no question {', '.join(unknown)}")
    content = repr([(i.id, i.written, i.reference, i.golds, i.why) for i in items])
    return GoldenSet(
        tuple(items),
        _header(text, "Drafted by"),
        _header(text, "Reviewed by"),
        _header(text, "Signed off"),
        hashlib.sha256(content.encode()).hexdigest()[:12],
        report_half,
    )


def load(path: Path = GOLDEN) -> GoldenSet:
    return parse(path.read_text())


def half(golden: GoldenSet, name: str) -> list[str]:
    """The ids in the "report" half or the "tune" half, in the file's order."""
    if not golden.report_half:
        raise ValueError("the golden file names no report half")
    wanted = name == "report"
    return [i.id for i in golden.items if (i.id in golden.report_half) is wanted]


def select(golden: GoldenSet, wanted: list[str]) -> list[Item]:
    """The questions to run: all of them, or those asked for.

    Until the set is signed off, only the five BEFORE_SIGN_OFF questions may run.
    """
    by_id = {i.id: i for i in golden.items}
    unknown = [w for w in wanted if w not in by_id]
    if unknown:
        raise ValueError(f"no question {', '.join(unknown)}")
    if not golden.approved:
        extra = [w for w in wanted if w not in BEFORE_SIGN_OFF]
        if extra:
            raise ValueError(
                f"the golden set is not signed off, so only {', '.join(BEFORE_SIGN_OFF)} may run"
            )
        wanted = wanted or list(BEFORE_SIGN_OFF)
    return [by_id[w] for w in wanted] if wanted else list(golden.items)

"""Reading the golden set, and refusing to run it before a person has signed it off."""

import re
from collections import Counter

import pytest

import golden
from golden import Gold, GoldenSet, Item

TEXT = """# Golden set

- **Drafted by:** a model
- **Reviewed by:** {reviewed}
- **Signed off:** {signed}

## Answerable

### A01 · what

**Question:** What is faithfulness?

**Reference answer:** Claims backed by the context.

**Gold:** ragas, p. 3

> Faithfulness refers to
> the idea.

### A33 · comparison

**Question:** How do @Ragas and @ARES differ?

**Reference answer:** One needs labels.

**Gold:** ragas, pp. 1-2

> first

**Gold:** ares, p. 4

> second

## Unanswerable

### U01 · near-miss

**Question:** How long does it take?

**Why unanswerable:** Not said.
"""


def made(reviewed: str = "pending", signed: str = "pending") -> GoldenSet:
    return golden.parse(TEXT.format(reviewed=reviewed, signed=signed))


def test_parse_reads_questions_references_and_passages() -> None:
    first, comparison, unanswerable = made().items
    assert (first.id, first.kind, first.answerable) == ("A01", "what", True)
    assert first.golds == (Gold("ragas", 3, 3, "Faithfulness refers to\nthe idea."),)
    assert [(g.paper, g.page_start, g.page_end) for g in comparison.golds] == [
        ("ragas", 1, 2),
        ("ares", 4, 4),
    ]
    assert (unanswerable.answerable, unanswerable.reference, unanswerable.golds) == (
        False,
        None,
        (),
    )
    assert unanswerable.why == "Not said."
    assert made().drafted_by == "a model"


@pytest.mark.parametrize(
    ("find", "put", "message"),
    [
        ("**Question:** What is faithfulness?", "", "A01 has no question"),
        ("**Reference answer:** Claims backed by the context.", "", "A01 needs"),
        ("**Gold:** ragas, p. 3", "", "A01 needs"),
        ("### U01", "### A01", "A01 needs"),
        ("### A33", "### A01", "share an id"),
    ],
)
def test_parse_refuses_an_incomplete_or_repeated_question(
    find: str, put: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        golden.parse(TEXT.replace(find, put))


def test_the_fingerprint_follows_the_questions_not_the_sign_off() -> None:
    assert made().fingerprint == made("a person", "2026-12-11").fingerprint
    edited = golden.parse(TEXT.replace("How long does it take?", "How long?"))
    assert edited.fingerprint != made().fingerprint


@pytest.mark.parametrize(
    ("reviewed", "signed", "approved"),
    [
        ("pending", "pending", False),
        ("a person", "pending", False),
        ("pending", "2026-12-11", False),
        ("", "2026-12-11", False),
        ("a person", "2026-12-11", True),
    ],
)
def test_approved_needs_a_reviewer_and_a_sign_off(
    reviewed: str, signed: str, approved: bool
) -> None:
    assert made(reviewed, signed).approved is approved


def test_a_mention_becomes_the_papers_short_name_and_id_list() -> None:
    item = Item("A33", "comparison", "Do @ARES and @Ragas differ from @Self-RAG?", "r", ())
    assert item.question == "Do ARES and Ragas differ from Self-RAG?"
    assert item.mentions == ("ares", "ragas", "selfrag")


@pytest.mark.parametrize(
    "written",
    [
        "@Seven Failure Points and @Making Retrieval-Augmented Language Models Robust?",
        # The names from before titles were cut at a whole phrase.
        "@Seven Failure Points When and @Making Retrieval-Augmented?",
    ],
)
def test_old_and_new_short_names_both_become_what_the_app_inserts_now(written: str) -> None:
    item = Item("A40", "comparison", written, "r", ())
    assert item.question == (
        "Seven Failure Points and Making Retrieval-Augmented Language Models Robust?"
    )
    assert item.mentions == ("failures", "robust")


def test_before_sign_off_only_the_five_may_run() -> None:
    found = golden.load()
    unsigned = GoldenSet(found.items, "a model", "pending", "pending", found.fingerprint)
    assert [i.id for i in golden.select(unsigned, [])] == list(golden.BEFORE_SIGN_OFF)
    assert [i.id for i in golden.select(unsigned, ["U15"])] == ["U15"]
    with pytest.raises(ValueError, match="not signed off"):
        golden.select(unsigned, ["A01", "A02"])


def test_after_sign_off_everything_may_run() -> None:
    approved = made("a person", "2026-12-11")
    assert [i.id for i in golden.select(approved, [])] == ["A01", "A33", "U01"]
    assert [i.id for i in golden.select(approved, ["U01"])] == ["U01"]


def test_an_unknown_id_is_refused() -> None:
    with pytest.raises(ValueError, match="no question Z99"):
        golden.select(made(), ["Z99"])


def test_the_report_half_is_read_and_the_rest_is_for_tuning() -> None:
    found = golden.parse("- **Report half:** A33, U01\n" + TEXT)
    assert golden.half(found, "report") == ["A33", "U01"]
    assert golden.half(found, "tune") == ["A01"]


def test_a_report_half_must_exist_and_name_real_questions() -> None:
    with pytest.raises(ValueError, match="names no report half"):
        golden.half(made(), "report")
    with pytest.raises(ValueError, match="names no question Z99"):
        golden.parse("- **Report half:** Z99\n" + TEXT)


def test_the_real_report_half_is_a_balanced_half() -> None:
    found = golden.load()
    kinds = Counter(i.kind for i in found.items if i.id in found.report_half)
    assert kinds == {
        "what": 4,
        "how": 4,
        "numbers": 4,
        "why": 4,
        "comparison": 4,
        "near-miss": 5,
        "off-topic": 2,
        "false-premise": 3,
    }
    assert len(golden.half(found, "tune")) == len(golden.half(found, "report")) == 30


def test_the_real_file_has_the_agreed_shape() -> None:
    found = golden.load()
    answerable = [i for i in found.items if i.answerable]
    kinds = [i.kind for i in found.items if not i.answerable]
    assert (len(answerable), len(kinds)) == (40, 20)
    assert (kinds.count("near-miss"), kinds.count("off-topic"), kinds.count("false-premise")) == (
        10,
        4,
        6,
    )
    comparisons = [i for i in answerable if i.kind == "comparison"]
    assert len(comparisons) >= 8
    assert all(len(i.mentions) == 2 and len(i.golds) >= 2 for i in comparisons)
    # Every @-mention was recognised. ("EM@500" is a metric, not a mention.)
    assert not any(re.search(r"(?<!\w)@", i.question) for i in found.items)
    assert set(golden.BEFORE_SIGN_OFF) <= {i.id for i in found.items}

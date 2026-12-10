"""The numbers, worked out from the kept answers. No network, so a report can be redone freely."""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from typing import Any

from golden import Item

Row = dict[str, Any]


def share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def recall(retrieved: Mapping[str, Row]) -> Row:
    """recall: gold passages found, over all gold passages. complete: questions with every one."""
    golds = [found for r in retrieved.values() for found in r["found"]]
    complete = [all(r["found"]) for r in retrieved.values() if r["found"]]
    return {
        "recall": share(sum(golds), len(golds)),
        "gold_passages": len(golds),
        "complete": share(sum(complete), len(complete)),
        "questions": len(complete),
        "missed": sorted(i for i, r in retrieved.items() if r["found"] and not all(r["found"])),
    }


def threshold_sweep(
    items: Sequence[Item], best: Mapping[str, float | None], thresholds: Sequence[float]
) -> list[Row]:
    """For each minimum similarity: what the search alone would refuse, before any model."""
    rows: list[Row] = []
    for threshold in thresholds:
        refused = {i.id for i in items if (best.get(i.id) or 0.0) < threshold}
        row: Row = {
            "threshold": threshold,
            "answerable_refused": sorted(i.id for i in items if i.answerable and i.id in refused),
        }
        for kind in ("near-miss", "off-topic", "false-premise"):
            of_kind = [i for i in items if i.kind == kind]
            row[kind] = f"{sum(i.id in refused for i in of_kind)}/{len(of_kind)}"
        rows.append(row)
    return rows


def how_refused(record: Row) -> str:
    """Where a refusal came from."""
    if record["status"] == "answered":
        return "answered"
    if not record["sources_sent"]:
        return "search"  # below the minimum similarity: no model asked
    return "checks" if record["status"] == "unverified" else "model"


def cited_and_supported(record: Row) -> bool:
    """Every sentence cites a passage, and the judge found every one fully supported."""
    verdicts: list[Row] = record.get("verdicts") or []
    return (
        bool(verdicts)
        and all(s["cites"] for s in record["sentences"])
        and all(v["verdict"] == "supported" for v in verdicts)
    )


def summary(items: Sequence[Item], records: Mapping[str, Row]) -> Row:
    """Every metric of one run, over the questions that have a record."""
    run = [(i, records[i.id]) for i in items if i.id in records]
    answerable = [r for i, r in run if i.answerable]
    unanswerable = [(i, r) for i, r in run if not i.answerable]

    judged = [r for r in answerable if r["status"] == "answered" and "verdicts" in r]
    verdicts = [v for r in judged for v in r["verdicts"]]
    cited = sum(len(s["cites"]) for r in judged for s in r["sentences"])
    supporting = sum(len(v["supporting"]) for v in verdicts)

    by_kind: Row = {}
    for kind in ("near-miss", "off-topic", "false-premise"):
        of_kind = [r for i, r in unanswerable if i.kind == kind]
        by_kind[kind] = f"{sum(r['status'] != 'answered' for r in of_kind)}/{len(of_kind)}"
    where = [how_refused(r) for _, r in unanswerable]
    corrected = [
        (i.id, r)
        for i, r in unanswerable
        if r["status"] == "answered" and r.get("corrects_premise")
    ]
    # The owner's rule (2.5): a correction counts only if every sentence is cited and supported.
    counted = sorted(item_id for item_id, r in corrected if cited_and_supported(r))
    refused = sum(w != "answered" for w in where)
    notes = [r for _, r in run if r.get("not_covered") and r["status"] != "answered"]

    first = [r["first_delta_s"] for _, r in run if r["first_delta_s"] is not None]
    used = [r["usage"] for _, r in run if r["usage"]]
    models: dict[str, int] = {}
    for _, r in run:
        if r["model"]:
            models[r["model"]] = models.get(r["model"], 0) + 1

    return {
        "questions": len(run),
        "answered_of_answerable": share(
            sum(r["status"] == "answered" for r in answerable), len(answerable)
        ),
        "wrongly_refused": sorted(r["id"] for r in answerable if r["status"] != "answered"),
        "faithfulness": share(sum(v["verdict"] == "supported" for v in verdicts), len(verdicts)),
        "faithfulness_with_partly": share(
            sum(v["verdict"] != "unsupported" for v in verdicts), len(verdicts)
        ),
        "citation_accuracy": share(supporting, cited),
        "sentences_judged": len(verdicts),
        # The headline: refused, or corrected a false premise with cited, supported sentences.
        "abstention": share(refused + len(counted), len(where)),
        "abstention_strict": share(refused, len(where)),
        "abstention_by_kind": by_kind,
        "refused_by": {w: where.count(w) for w in sorted(set(where))},
        "answered_anyway": sorted(i.id for i, r in unanswerable if r["status"] == "answered"),
        "premise_corrected": counted,
        "premise_corrected_unsupported": sorted(
            item_id for item_id, _ in corrected if item_id not in counted
        ),
        "notes": len(notes),
        "notes_that_answer": sorted(r["id"] for r in notes if r.get("note_answers")),
        "first_token_median_s": round(statistics.median(first), 2) if first else None,
        "first_token_worst_s": round(max(first), 2) if first else None,
        "input_tokens": sum(u["input_tokens"] for u in used),
        "output_tokens": sum(u["output_tokens"] for u in used),
        "models": models,
    }


def hand_check_sheet(records: Mapping[str, Row], count: int) -> str:
    """Judged answers, spread across the set, for a person to say whether the judge is right."""
    judged = sorted((r for r in records.values() if r.get("verdicts")), key=lambda r: r["id"])
    if len(judged) > count:
        step = len(judged) / count
        judged = [judged[int(i * step)] for i in range(count)]
    lines = [
        "# Does the judge agree with a person?",
        "",
        "For each sentence, read the passages it cites, then write **agree** or **disagree**",
        "(with what you would have said) after the judge's verdict.",
    ]
    for r in judged:
        lines += ["", "---", "", f"## {r['id']}. {r['question']}"]
        for position, (sentence, verdict) in enumerate(
            zip(r["sentences"], r["verdicts"], strict=True), start=1
        ):
            cites = ", ".join(f"[{n}]" for n in sentence["cites"])
            lines += [
                "",
                f"**{position}.** {sentence['text']} (cites {cites})",
                "",
                f"Judge: **{verdict['verdict']}**, supported by {verdict['supporting']}. Person: ",
            ]
        for number, text in sorted(r["passages"].items(), key=lambda p: int(p[0])):
            lines += ["", f"Passage [{number}]", "", "```text", text, "```"]
    return "\n".join(lines) + "\n"

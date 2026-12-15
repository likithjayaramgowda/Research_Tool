"""The evaluation harness's commands. Run from the repository root; see evals/README.md.

uv run python evals/cli.py export          # once: copy the demo papers (read-only)
uv run python evals/cli.py load            # into local Supabase
uv run python evals/cli.py check           # does every gold passage exist where it says?
uv run python evals/cli.py vectors         # embed the questions (through Modal)
uv run python evals/cli.py retrieval       # recall and thresholds; no language model
uv run python evals/cli.py run baseline    # answers and the judge; uses Groq quota
uv run python evals/cli.py report baseline
uv run python evals/cli.py hand-check baseline
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "worker"), str(ROOT / "evals")]

import corpus  # noqa: E402
import golden  # noqa: E402
import judge  # noqa: E402
import metrics  # noqa: E402
import runner  # noqa: E402
from app import questions  # noqa: E402
from app.supabase import Connection  # noqa: E402
from litlens_core.answer import ANSWER, AnswerSettings  # noqa: E402
from litlens_core.llm import GroqProvider, LLMClient, ProviderExhaustedError  # noqa: E402

Row = dict[str, Any]
PROVIDER = "groq"
THRESHOLDS = (0.78, 0.80, 0.82, 0.83, 0.84, 0.845, 0.85, 0.855, 0.86, 0.87, 0.88, 0.90)


def results_folder(approved: bool) -> Path:
    """Results on a draft set stay in the ignored cache: only signed-off runs are worth keeping."""
    return ROOT / "evals" / ("results" if approved else ".cache/draft-results")


def git_sha() -> str:
    command = ["git", "rev-parse", "--short", "HEAD"]
    return subprocess.run(command, cwd=ROOT, capture_output=True, text=True).stdout.strip()


def run_header(config: runner.Config, golden_set: golden.GoldenSet) -> Row:
    """What every kept run says about itself (D24d): provider, models, prompt versions."""
    return {
        "config": config.name,
        "provider": PROVIDER,
        "models": [config.model],
        "prompt_version": ANSWER.stamp,
        "judge_model": judge.JUDGE_MODEL,
        "judge_prompts": [judge.SUPPORT.stamp, judge.NOTE.stamp, judge.PREMISE.stamp],
        "top_n": config.top_n,
        "min_similarity": config.min_similarity,
        "keyword": config.keyword,
        "golden": golden_set.fingerprint,
        "signed_off": golden_set.approved,
        "git_sha": git_sha(),
    }


#: A run can be carried on later only if none of these has changed.
SAME_RUN = ("models", "prompt_version", "judge_model", "top_n", "min_similarity", "keyword")


def open_run(path: Path, header: Row) -> Row:
    """The saved run to carry on, or a new one."""
    if path.exists():
        saved = json.loads(path.read_text())
        changed = [k for k in (*SAME_RUN, "golden") if saved["run"][k] != header[k]]
        if changed:
            raise SystemExit(
                f"{path.name} was made with a different {', '.join(changed)}. Move it aside."
            )
        return saved
    return {"run": {**header, "started_at": datetime.now(UTC).isoformat()}, "items": {}}


def save(path: Path, run: Row) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n")


def services(
    vectors: dict[str, list[float]], client: LLMClient | None, settings: AnswerSettings
) -> questions.Services:
    def need_client() -> LLMClient:
        assert client is not None, "this step must not call a model"
        return client

    return questions.Services(runner.Cached(vectors), need_client, settings)


def database(keyword: str) -> runner.EvalDb:
    url, key = corpus.local_keys()
    return runner.EvalDb(url, key, Connection(url).send, keyword)


# ── commands ────────────────────────────────────────────────────────────────────────────────
def check() -> int:
    """Every gold passage must be in the paper it names, on the pages it names."""
    found = golden.load()
    papers, chunks = corpus.read()
    ids = corpus.paper_ids(papers)
    problems: list[str] = []
    for item in found.items:
        for gold in item.golds:
            holding = corpus.gold_chunks(chunks, ids[gold.paper], gold)
            if not holding:
                problems.append(f"{item.id}: the passage is not in {gold.paper} word for word")
            elif (gold.page_start, gold.page_end) not in {
                (c["page_start"], c["page_end"]) for c in holding
            }:
                pages = sorted({(c["page_start"], c["page_end"]) for c in holding})
                problems.append(f"{item.id}: {gold.paper} has it on pages {pages}")
        if item.kind == "comparison" and len(item.mentions) < 2:
            problems.append(f"{item.id}: a comparison needs two @-mentions")
    answerable = sum(i.answerable for i in found.items)
    print(f"{answerable} answerable, {len(found.items) - answerable} unanswerable")
    print(f"drafted by: {found.drafted_by}")
    print(f"reviewed by: {found.reviewed_by}; signed off: {found.signed_off}")
    for problem in problems:
        print("PROBLEM", problem)
    return 1 if problems else 0


def vectors(only: list[str]) -> int:
    """Embed the questions. The whole set, since a vector is not a run."""
    found = golden.load()
    asked = [i.question for i in found.items if not only or i.id in only]
    print(f"embedded {corpus.add_vectors(asked, corpus.hosted_embed)} new questions")
    return 0


def chosen(found: golden.GoldenSet, only: list[str], half: str | None) -> list[golden.Item]:
    """The questions to run: those named, one half, or all."""
    if only and half:
        raise ValueError("use --only or --half, not both")
    return golden.select(found, golden.half(found, half) if half else only)


def retrieval(only: list[str], half: str | None = None) -> int:
    """recall@5 and @10, keyword all-words against any-word, and the threshold sweep."""
    found = golden.load()
    items = chosen(found, only, half)
    ids = corpus.paper_ids(corpus.read()[0])
    known = corpus.read_vectors()
    out: Row = {"golden": found.fingerprint, "git_sha": git_sha(), "variants": {}}
    best: dict[str, float | None] = {}
    for keyword in ("all", "any"):
        db = database(keyword)
        for top_n in (5, 10):
            # No minimum here: recall is about what the search ranks, not what it refuses.
            svc = services(known, None, AnswerSettings(min_similarity=0.0, top_n=top_n))
            got = {i.id: runner.retrieve(i, db, svc, ids) for i in items}
            scored = metrics.recall(got)
            out["variants"][f"{keyword}-words@{top_n}"] = scored
            print(f"keyword {keyword}-words, top {top_n}: {json.dumps(scored)}")
            if keyword == "all" and top_n == 10:
                best = {i: r["best_similarity"] for i, r in got.items()}
    out["best_similarity"] = best
    out["thresholds"] = metrics.threshold_sweep(items, best, THRESHOLDS)
    for row in out["thresholds"]:
        print(json.dumps(row))
    name = f"retrieval-{half}.json" if half else "retrieval.json"
    save(results_folder(found.approved) / name, out)
    return 0


def is_night(hour: int) -> bool:
    """11 pm to 7 am on this machine's clock, when the live site is quiet."""
    return hour >= 23 or hour < 7


def local_hour() -> int:
    return datetime.now().hour


def run(
    name: str,
    only: list[str],
    half: str | None = None,
    max_tokens: int = runner.MAX_TOKENS_A_RUN,
) -> int:
    """Answer and judge each question, saving after each, so a stopped run carries on."""
    config = runner.CONFIGS[name]
    found = golden.load()
    items = chosen(found, only, half)
    key = os.environ.get("GROQ_API_KEY", "")
    if not key:
        raise SystemExit("GROQ_API_KEY is not set (set -a; . ./.env.local; set +a)")
    path = results_folder(found.approved) / f"{name}.json"
    kept = open_run(path, run_header(config, found))
    ids = corpus.paper_ids(corpus.read()[0])
    known = corpus.read_vectors()
    db = database(config.keyword)
    client, noting = runner.client_for(GroqProvider(key), config.model)
    judging = LLMClient(GroqProvider(key), [judge.JUDGE_MODEL], max_wait_s=90)
    svc = services(known, client, config.settings())
    ledger = runner.Ledger(runner.default_ledger_path())
    pacer = runner.Pacer(ledger=ledger)
    for item in items:
        record = kept["items"].get(item.id)
        unfinished = record is None or "judge" not in record
        # Everything evals spent in the last 24 hours, by any run: not only this sitting's.
        most = max(ledger.used().values(), default=0)
        if unfinished and most + runner.TOKENS_A_QUESTION > max_tokens:
            print(
                f"stopped at the cap of {max_tokens} tokens per model in any 24 hours "
                f"({most} used); run again later"
            )
            return 3
        try:
            if record is None:
                record = runner.answer(item, db, svc, ids, noting, pacer, config.model)
                kept["items"][item.id] = record
                save(path, kept)
            if "judge" not in record:
                truth = item.why if item.kind == "false-premise" else None
                record = judge.judge(record, judging, pacer, truth)
                kept["items"][item.id] = record
                save(path, kept)
        except (runner.OutOfQuotaError, ProviderExhaustedError):
            print("a model is out of quota; run this again later to carry on")
            return 2
        shown = [v["verdict"] for v in record.get("verdicts", [])]
        print(
            f"{item.id} {record['status']:11} {record['model'] or '(no model)':20} "
            f"first token {record['first_delta_s'] or 0:.1f}s {shown}",
            flush=True,
        )
    return report(name, half)


def report(name: str, half: str | None = None) -> int:
    found = golden.load()
    kept = json.loads((results_folder(found.approved) / f"{name}.json").read_text())
    items, records = list(found.items), kept["items"]
    if half:
        wanted = set(golden.half(found, half))
        items = [i for i in items if i.id in wanted]
        records = {i: r for i, r in records.items() if i in wanted}
    print(json.dumps(kept["run"], indent=1))
    print(json.dumps(metrics.summary(items, records), indent=1))
    return 0


def hand_check(name: str, count: int) -> int:
    found = golden.load()
    folder = results_folder(found.approved)
    kept = json.loads((folder / f"{name}.json").read_text())
    path = folder / f"{name}-judge-check.md"
    path.write_text(metrics.hand_check_sheet(kept["items"], count))
    print(path)
    return 0


def ids_of(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="LitLens's evaluation harness.")
    steps = parser.add_subparsers(dest="step", required=True)
    for simple in ("export", "load", "check"):
        steps.add_parser(simple)
    steps.add_parser("vectors").add_argument("--only", type=ids_of, default=[])
    searching = steps.add_parser("retrieval")
    searching.add_argument("--only", type=ids_of, default=[])
    running = steps.add_parser("run")
    running.add_argument("config", choices=sorted(runner.CONFIGS))
    running.add_argument("--only", type=ids_of, default=[])
    reporting = steps.add_parser("report")
    reporting.add_argument("config", choices=sorted(runner.CONFIGS))
    running.add_argument("--max-tokens", type=int, default=runner.MAX_TOKENS_A_RUN)
    running.add_argument("--daytime", action="store_true", help="run outside 11 pm to 7 am")
    for parser_with_half in (searching, running, reporting):
        parser_with_half.add_argument("--half", choices=("report", "tune"))
    checking = steps.add_parser("hand-check")
    checking.add_argument("config", choices=sorted(runner.CONFIGS))
    checking.add_argument("--count", type=int, default=10)
    args = parser.parse_args(argv)

    if args.step == "export":
        papers, chunks = corpus.export()
        print(f"exported {papers} papers, {chunks} passages")
        return 0
    if args.step == "load":
        corpus.load()
        print("loaded into local Supabase")
        return 0
    if args.step == "check":
        return check()
    try:
        if args.step == "vectors":
            return vectors(args.only)
        if args.step == "retrieval":
            return retrieval(args.only, args.half)
        if args.step == "run":
            if not (args.daytime or is_night(local_hour())):
                raise SystemExit(
                    "evals run at night (11 pm to 7 am): the live site shares the quota. "
                    "Add --daytime to run now."
                )
            return run(args.config, args.only, args.half, args.max_tokens)
    except ValueError as error:
        raise SystemExit(str(error)) from error
    if args.step == "report":
        return report(args.config, args.half)
    return hand_check(args.config, args.count)


if __name__ == "__main__":
    raise SystemExit(main())

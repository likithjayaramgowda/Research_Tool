"""The demo papers on this machine, exactly as production has them.

Three steps, each run once:

* `export` reads the 10 demo papers and their passages (with their vectors) from the hosted
  database, read-only, into `evals/.cache/corpus.json`.
* `load` puts them into the LOCAL database's demo collection, and adds a second copy of the
  search function that matches any word instead of every word, for the comparison.
* `vectors` embeds the golden questions on the hosted `embed` function, through the Modal worker,
  because vectors from different gte-small runtimes must never be mixed.

Nothing here writes to production.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from golden import PAPER_KEYS, ROOT, Gold

CACHE = ROOT / "evals" / ".cache"
CORPUS = CACHE / "corpus.json"
VECTORS = CACHE / "vectors.json"
DEMO = "00000000-0000-0000-0000-0000000000de"
DB_CONTAINER = "supabase_db_litlens"

#: The one line of Likith's hybrid_search that differs between the two keyword variants. The live
#: function has used ANY_WORD since the migration of 2026-12-18 (before it, ALL_WORDS), so `load`
#: builds both comparison functions from whichever it finds.
ALL_WORDS = "websearch_to_tsquery('english', query_text)"
#: Any word may match: the same stemmed words, joined with OR instead of AND.
# (Written as cast() because it sits in a FROM clause, where "::tsquery" is a syntax error.)
ANY_WORD = "cast(replace(plainto_tsquery('english', query_text)::text, '&', '|') as tsquery)"
ANY_WORD_FUNCTION = "hybrid_search_anyword"
ALL_WORDS_FUNCTION = "hybrid_search_allwords"

Row = dict[str, Any]


def _rows(output: str) -> list[Row]:
    """The rows in what `supabase db query --output-format json` prints."""
    found = json.loads(output[output.index("{") :])
    return cast(list[Row], found["rows"] if "rows" in found else found["data"]["rows"])


def hosted(sql: str) -> list[Row]:
    """Run a query on the hosted database, in a read-only transaction."""
    command = ["supabase", "db", "query", "--remote", "--read-only", sql, "--output-format", "json"]
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
    return _rows(done.stdout)


def export(query: Callable[[str], list[Row]] = hosted, path: Path = CORPUS) -> tuple[int, int]:
    """Write the demo papers and passages to the cache. Returns how many of each."""
    papers = [
        cast(Row, r["row"])
        for r in query(
            f"select to_jsonb(p) as row from public.papers p where p.collection_id = '{DEMO}'"
        )
    ]
    chunks: list[Row] = []
    for paper in papers:  # one at a time: all of them at once is too much for one reply
        found = query(
            "select to_jsonb(k) - 'fts' as row from public.chunks k "
            f"where k.paper_id = '{paper['id']}' order by k.ordinal"
        )
        chunks += [cast(Row, r["row"]) for r in found]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"papers": papers, "chunks": chunks}))
    return len(papers), len(chunks)


def read(path: Path = CORPUS) -> tuple[list[Row], list[Row]]:
    found = json.loads(path.read_text())
    return found["papers"], found["chunks"]


def paper_ids(papers: Sequence[Row]) -> dict[str, str]:
    """Paper key (as in the golden file) -> paper id."""
    return {PAPER_KEYS[str(p["arxiv_id"])]: str(p["id"]) for p in papers}


def squash(text: str) -> str:
    return " ".join(text.split())


def holds(chunk_text: str, gold: Gold) -> bool:
    """Does this passage contain the gold text? Spacing and line breaks do not matter."""
    return squash(gold.text) in squash(chunk_text)


def gold_chunks(chunks: Sequence[Row], paper_id: str, gold: Gold) -> list[Row]:
    """The paper's passages that contain the gold text (neighbouring passages can overlap)."""
    return [c for c in chunks if str(c["paper_id"]) == paper_id and holds(str(c["text"]), gold)]


# ── the local database ──────────────────────────────────────────────────────────────────────
def psql(sql: str) -> str:
    """Run SQL in the local database container. There is no way to point this anywhere else."""
    command = ["docker", "exec", "-i", DB_CONTAINER, "psql", "-U", "postgres", "-X", "-q", "-At"]
    done = subprocess.run(
        [*command, "-v", "ON_ERROR_STOP=1"], input=sql, capture_output=True, text=True
    )
    if done.returncode:
        raise RuntimeError(done.stderr.strip())
    return done.stdout.strip()


def insert_sql(table: str, rows: Sequence[Row]) -> str:
    """An insert of these JSON rows into a table, column names taken from the rows."""
    columns = ", ".join(f'"{name}"' for name in rows[0])
    data = json.dumps(list(rows))
    assert "$rows$" not in data
    return (
        f"insert into public.{table} ({columns}) "
        f"select {columns} from jsonb_populate_recordset(null::public.{table}, $rows${data}$rows$);"
    )


def keyword_variant_sql(definition: str, keyword: str, function: str) -> str:
    """The search function again, under another name, with the keyword half of the kind asked for.

    `keyword` is "any" or "all". The definition may be either kind already.
    """
    wanted, other = (ANY_WORD, ALL_WORDS) if keyword == "any" else (ALL_WORDS, ANY_WORD)
    if wanted not in definition and other not in definition:
        raise ValueError("hybrid_search no longer builds its keyword query the way this expects")
    return definition.replace(other, wanted).replace("public.hybrid_search(", f"public.{function}(")


def any_word_sql(definition: str) -> str:
    """The search function again, with the keyword half matching any word."""
    return keyword_variant_sql(definition, "any", ANY_WORD_FUNCTION)


def all_words_sql(definition: str) -> str:
    """The search function again, with the keyword half needing every word (the baseline's)."""
    return keyword_variant_sql(definition, "all", ALL_WORDS_FUNCTION)


def load(path: Path = CORPUS, run: Callable[[str], str] = psql) -> None:
    """Replace the local demo collection with the exported one, and add both keyword searches."""
    papers, chunks = read(path)
    # The demo guard refuses to delete a cited paper, so the local answers go first.
    run(
        "begin; delete from public.demo_answers; "
        f"delete from public.papers where collection_id = '{DEMO}'; "
        + insert_sql("papers", papers)
        + insert_sql("chunks", chunks)
        + " commit;"
    )
    definition = run(
        "select pg_get_functiondef(p.oid) from pg_proc p "
        "where p.pronamespace = 'public'::regnamespace and p.proname = 'hybrid_search';"
    )
    run(
        f"{any_word_sql(definition)};\n{all_words_sql(definition)};\n"
        f"grant execute on function public.hybrid_search, public.{ANY_WORD_FUNCTION}, "
        f"public.{ALL_WORDS_FUNCTION} to service_role;\nnotify pgrst, 'reload schema';"
    )


def local_keys() -> tuple[str, str]:
    """The local Supabase URL and service key. Refuses anything that is not this machine."""
    done = subprocess.run(
        ["supabase", "status", "-o", "env"], cwd=ROOT, capture_output=True, text=True, check=True
    )
    found = dict(
        line.split("=", 1) for line in done.stdout.splitlines() if "=" in line and line[0].isupper()
    )
    url, key = found["API_URL"].strip('"'), found["SERVICE_ROLE_KEY"].strip('"')
    if urlsplit(url).hostname not in ("127.0.0.1", "localhost"):
        raise RuntimeError("evals only ever use a database on this machine")
    return url, key


# ── question vectors ────────────────────────────────────────────────────────────────────────
def read_vectors(path: Path = VECTORS) -> dict[str, list[float]]:
    return json.loads(path.read_text()) if path.exists() else {}


def add_vectors(
    questions: Sequence[str],
    embed: Callable[[list[str]], list[list[float]]],
    path: Path = VECTORS,
) -> int:
    """Embed the questions not yet in the cache. Returns how many were new."""
    known = read_vectors(path)
    missing = [q for q in dict.fromkeys(questions) if q not in known]
    if missing:
        known.update(zip(missing, embed(missing), strict=True))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(known))
    return len(missing)


def hosted_embed(questions: list[str]) -> list[list[float]]:
    """The hosted `embed` function, through the worker (it alone holds the key for it, D22)."""
    from litlens_worker import app as modal_app

    with modal_app.app.run():
        return modal_app.embed_questions.remote(questions)

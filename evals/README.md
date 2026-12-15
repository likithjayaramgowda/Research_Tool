# Evals

How good are LitLens's answers? This measures it on the 10 demo papers, with a golden set of
40 questions the papers answer and 20 they don't ([golden.md](../docs/eval/golden.md)).

It calls the API's own `ask()` function, so the search, prompt, model chain, citation checks and
refusals being measured are the ones students get. The database is a local copy of the demo papers.

## What it measures

| Metric | Meaning | Target |
|---|---|---|
| recall@10 | share of gold passages among the 10 the search returns (also @5) | ≥ 0.85 |
| faithfulness | share of answer sentences a judge finds fully supported by their cited passages | ≥ 0.90 |
| citation accuracy | share of citations whose passage supports the sentence | ≥ 0.90 |
| abstention | share of the 20 unanswerable questions that get "I can't find this", or correct a false premise with every sentence cited and supported | ≥ 0.90 |
| abstention, strict | refusals only | |
| notes that answer | "not covered" notes that answer the question instead of naming the gap | 0 |
| first token | median seconds to the first words (see below) | < 4 |

**First token is not end to end.** The question's vector is cached and the database is local, so it
leaves out the hosted embedding call and the network. It is mostly the model's own speed.

## Run it
From the repo root. You need local Supabase running, the Supabase CLI linked to the project (for
the one-time export), Modal signed in (for the one-time embedding) and `GROQ_API_KEY`.

```bash
uv run python evals/cli.py export      # once: the demo papers from hosted, read-only
supabase start
uv run python evals/cli.py load        # replaces the LOCAL demo collection
uv run python evals/cli.py check       # every gold passage exists, word for word, on its page
uv run python evals/cli.py vectors     # embed the questions on the hosted embedder
uv run python evals/cli.py retrieval   # recall, all-words vs any-word, threshold sweep; no LLM

set -a; . ./.env.local; set +a         # GROQ_API_KEY
uv run python evals/cli.py run baseline      # or 20b-first, top5, any-word, threshold-084
uv run python evals/cli.py report baseline
uv run python evals/cli.py hand-check baseline   # 10 answers to check the judge by hand

supabase db reset --local              # before running the other test suites again
```

Until the golden set is signed off, only five questions may run, and their results stay in
`evals/.cache/` (not committed). Signed-off results go to `evals/results/`.

A run saves after every question. Each configuration asks **one model, with no fallback**: if its
quota runs out the run stops, and the same command carries on later. It refuses to carry on if the
questions or settings changed in between.

**Runs happen at night and are capped.** The live site shares the Groq quota, so `run` refuses
outside 11 pm to 7 am (`--daytime` overrides) and stops before any model passes 100,000 tokens in
any 24 hours (`--max-tokens` changes it). Every token a run spends, answers and judge alike, is
written to one file per machine (`~/.local/state/litlens/eval-token-ledger.jsonl`, or
`$LITLENS_EVAL_LEDGER`), so the cap counts every run and every sitting of the last 24 hours, in any
checkout. If it stops, run again later. It does not count the Groq use of the live site or of
`scripts/demo_answers.py`.

`load` builds both keyword searches locally (`hybrid_search_allwords` and `hybrid_search_anyword`)
from whichever one the live `hybrid_search` is, so the `baseline` and `any-word` configurations keep
meaning what they say now that production searches any word.

**Published numbers come from the report half** (`--half report`), which nothing is tuned on.
Try settings on the other half (`--half tune`). The split is recorded at the top of
[golden.md](../docs/eval/golden.md).

## The pieces

| File | Job |
|---|---|
| `golden.py` | reads the golden set from the Markdown file |
| `corpus.py` | the local copy of the demo papers, and the question vectors |
| `runner.py` | asks each question, paced to stay under Groq's per-minute limit |
| `judge.py` | a second model checks each sentence against the passages it cites |
| `metrics.py` | turns the saved answers into numbers |
| `cli.py` | the commands |

The judge is qwen, which is not one of the two models being compared, so neither marks its own
work. A judge can be wrong too: that is what `hand-check` is for.

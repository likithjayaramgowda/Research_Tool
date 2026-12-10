# LitLens

Ask questions of your research papers and get answers with a citation on every sentence.

LitLens is a RAG (retrieval-augmented generation) web app for research students. Upload up to 30
papers to a private workspace, then ask questions answered only from those papers. It also builds
paper cards, finds research gaps, and checks how relevant each paper is to your topic.

> **Status:** working prototype: sign-in, uploads, cited answers and a demo library. Paper cards
> and research gaps are not built yet. This is a portfolio project, not a product.

## Repo layout
| Folder | What it is |
|---|---|
| `apps/web` | Next.js web app |
| `api` | FastAPI service (`/api/v1`) |
| `worker` | Modal worker for uploads and long jobs |
| `packages/core` | Shared Python package |
| `supabase` | Database, security rules and the embedding function |
| `evals` | Answer-quality evaluations ([how to run them](evals/README.md)) |
| `docs` | Plan, architecture decision records, prompt log |

## Quick start
Needs git, Python tooling via [uv](https://docs.astral.sh/uv/), Node 22 and pnpm.

```bash
uv sync --all-packages              # Python deps (installs Python 3.12 if needed)
pnpm --dir apps/web install         # web deps
uv run pre-commit install           # git hooks

uv run pytest                       # Python tests
uv run uvicorn app.main:app --app-dir api --reload   # API on :8000
pnpm --dir apps/web dev             # web on :3000
```
See [CLAUDE.md](CLAUDE.md) for all commands and coding standards, and [docs/adr](docs/adr) for why
things are built this way.

## Configuration
Copy `.env.example` to `.env` and fill in values. Never commit `.env`.

## How I built it with AI

I am a data engineer, and I was new to web apps when I started. I built LitLens with Claude Code
(Anthropic's coding agent), and Claude wrote most of the code.

**What I do.** I decide what gets built. The requirements and the decision log
([requirements-and-decisions.md](docs/requirements-and-decisions.md)) are mine, and so are the
fixed choices such as free tiers only. I write one prompt per slice of work, answer the questions
it raises, and approve anything that changes production.

**What Claude does.** It writes the code, tests and decision records, and ends each slice with a
report that has to say what was verified, what was not, and what the weakest part is
(the contract is in [CLAUDE.md](CLAUDE.md)). For security rules and quotas it also has to break
its own code on purpose and show which test notices.

**You can check this.** Every prompt is saved as written in [docs/prompts](docs/prompts), and the
reasons behind the design are in [docs/adr](docs/adr).

### How the evaluation questions were made

Answer quality is measured on 60 questions about the demo papers
([golden-draft.md](docs/eval/golden-draft.md)): 40 the papers answer and 20 they don't.

- Claude Code **drafted** them from the stored text of the 10 papers. Each answerable question
  quotes the passage that answers it, and a script checks the quotation word for word. Each
  unanswerable one records the searches run over every paper to confirm the answer is missing.
- I **review** every question, edit or replace it, and sign the set off. The file records who
  drafted it and who reviewed it; until it is signed, the harness runs only five questions and
  publishes nothing.

This is weaker than questions written from scratch by someone who has not seen the search: a
drafter who reads the passages tends to reuse their words, which makes them easier to find. Read
the retrieval score with that in mind.

## Author
Likith Jayaram Gowda

## Licence
[MIT](LICENSE), copyright (c) 2026 Likith Jayaram Gowda.

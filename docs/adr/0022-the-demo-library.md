# 22. The demo library and its prepared answers

Date: 2026-12-08. Status: accepted for the papers; no answer is published yet.

## Context
Visitors without an account need something real to read and ask (R11, D8, D14), and suggested
questions must keep working when the AI allowance is spent (D24c). Only the worker may write the
demo (D31), and only it holds the service-role key (D22). The checks in D35 cannot catch a cited
sentence that says more than its passage does (open item 19).

## Decisions
- **A list in the repository** (`apps/web/src/lib/demo/papers.json`) names each paper with its
  licence and the SHA-256 of its PDF. The worker accepts no other file, so a wrong file cannot
  reach a library everyone reads. The web app shows each paper's licence from the same list.
- **Processing is the ordinary pipeline**, called directly by a hand-run Modal function. The
  queue is not used: only a signed-in user's upload can put a job on it, and adding a way for the
  service role would have needed a migration for ten papers.
- **Demo titles are arXiv's**, replacing the PDF's (four came out in capitals). D33 otherwise
  keeps the PDF's title; uploads are unchanged.
- **Answers are drafted through the API's own `ask()`** on a laptop, with passages read by the
  worker, so the Groq key stays out of Modal and the service key stays out of the laptop.
- **A person publishes.** A review sheet puts each sentence beside its passages. The only edit
  allowed is removing a sentence. No "not covered" note is stored (D35).
- **Publishing is one transaction** (`replace_demo_answers`, service role only): the whole new
  set, or, if any row is refused, the whole old one.
- **A cited demo paper cannot be processed again.** The pipeline itself refuses, so neither
  `demo_add --again` nor a queued job can give cited passages new ids. To reprocess one, publish a
  set that does not cite it first.
- **No cards or gaps tabs on `/demo`** until there is real data for them.

## Consequences
- Drafting showed the gap open item 19 describes: answers that passed every automatic check
  included a metric attributed to the wrong paper. Review is not optional.
- The refusal is in the worker, not the database: `replace_chunks` called by hand would still
  replace cited passages.
- The sample desk moved to the unlinked `/design/desk`, where the lens and citation-style tests
  keep their fixed data.

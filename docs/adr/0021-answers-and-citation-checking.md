# 21. How an answer is produced, checked, streamed and refused

Date: 2026-12-07
Status: Accepted (slice 2.3). Builds on ADR 0018 (LLM client), ADR 0019 (tokens, embeddings),
ADR 0020 (search); R5 and D23, D24.

## Context
Every sentence of an answer must cite a passage the student can open, and the citation must be
real. A model cannot be trusted to do that, so the API checks it with ordinary code.

## 1. The order of one question (`POST /api/v1/questions`)
validate (500 characters, far under the model's 512 tokens) → AI configured? → **charge**
(`record_usage`; `allowance_spent`, `ceiling_reached`) → embed the question with the caller's own
token → `hybrid_search` → refuse if nothing is close enough (ADR 0020) → stream the model's
answer → verify → save (signed-in only, D23). Anonymous demo answers are never stored, and demo
questions bypass metering (D24c) when a precomputed answer exists. A step that fails stops all the
later ones; tests record the order of calls, and a test per refusal checks nothing later ran.
There are **no refunds** (ADR 0018): a charge is a charge even if the AI then fails.

## 2. The wire protocol
Refusals before the answer starts are normal HTTP errors with `{"detail": {"code": …}}`. After
that the body is newline-delimited JSON: `start` (questions left), `delta` (draft text), `final`
(the checked answer, sources, papers, usage, timing) or `error`. The browser shows the draft
**without citation markers** and labels it "not checked yet", then replaces it with the checked
answer. The `final` event is sent **before** saving and token tallying, so the student never waits
for bookkeeping; the client reads to the end.

## 3. Verification (R5, `litlens_core.answer.verify`)
The answer is split into sentences. A sentence **passes** only if it has `[n]` markers, every `n`
is a source that was actually sent, and every double-quoted span appears verbatim in a cited
chunk (whitespace-normalised). Reasons it fails: `no_citation`, `unknown_source`,
`quote_not_found`, `unbalanced_quote`. Citation brackets `【n】` and `［n］` are read as `[n]`
first (real model output, see below); the number is checked exactly the same.

**Every sentence needs a citation. There is no exception.** An earlier design let a short "The
sources do not..." sentence through uncited; that was the one place unchecked text could reach the
student, so it was removed.

**"Not covered" is its own field.** The prompt (since `answer@3`) asks for one short phrase naming what
is missing, on a final line that starts `NOT COVERED:`, never an answer to the question. It is
parsed out before sentences are split and returned as `not_covered`, shown apart in neutral colours,
never with a chip, and only with a refusal (section "What this does not prove"). It is dropped (not shown) if it is longer than **150**
characters, contains quotation marks or carries a citation marker or bracket. A tag with nothing
after it still counts. If it is all the model wrote, the student sees the "I can't find this"
refusal plus the phrase. It is not saved with the answer (the saved format has no place for it).

**The label never claims absence:** "Not in the passages LitLens found:". A top-10 search can show
that something is in the papers, never that it is not.

**Nothing raw is shown, including while streaming.** The browser's draft drops every citation
marker (also `【8†L1-L4】`), a marker that has only half arrived, and the `NOT COVERED:` line from
its first letters on. A unit test cuts a reply at every position; a browser test records every
state of the page while a `【n】` reply streams. Saved sentences carry no brackets at all: the
chips are drawn from each sentence's list of cited chunk ids.

**What happens to a failing sentence:** it is **removed and counted**, never shown with a
citation. The answer says how many were removed. The answer becomes a refusal (`unverified`)
when no cited claim survives, or when more than half of the sentences fail.

## 3b. What reading real answers showed (2026-12-07, five RAG papers, real Groq)
Two answers had been refused as `unverified`. Causes, by whose fault:
* **Reflection tokens (5 sentences removed): the model drifted, the checker was too literal.** The
  model wrote citations as `【8】`. The number was real, the brackets were not `[8]`, so all five
  sentences had "no citation". Fixed in the checker (normalise the bracket, then check the number
  as usual) and in the prompt (ASCII brackets only).
* **RAGAS metrics (no sentence removed): neither.** The model said "The sources do not specify..."
  The checker accepted it as an uncited note, but `decide` called a note-only reply `unverified`.
  Fixed by the structured field above: it is now the "not found" refusal, not a failure.
* **Found while re-running: the checker was at fault again.** "... [3][5]. NOT COVERED: ..." on one
  line was read as an uncited sentence. The tag is now found after a sentence on the same line (in
  capitals only, so a claim saying "is not covered:" is not mistaken for it).
* **Model faults the checker rightly removes:** whole paraphrased sentences wrapped in quotation
  marks (not verbatim), and scare quotes around "primacy" and "recency". Prompt v2 says: prefer
  your own words; quote only a short exact phrase; never use quotation marks for stress.
Sentence splitting (lists, headings, "et al.") was not at fault in any of the removals.

Same seven questions, before and after (not a rate: seven questions, one run each):
| | Before | After the fixes and prompt v2 |
|---|---|---|
| Answered | 4 | 6 |
| Refused `unverified` | 2 | 0 |
| "Not found" (with the model's note) | 0 | 1 |
| Sentences removed in answered replies | 0 | 0 |
**The one "not found" was not a retrieval miss** (checked 2026-12-07; an earlier version of this
ADR guessed that it was). For "How is faithfulness computed in RAGAS?" the defining passage (RAGAS
paper, chunk 7, which holds the formula) was **sent, as source 6 of 10**, under the paper's title
"Ragas: Automated Evaluation of Retrieval Augmented Generation". The model refused with the
evidence in hand.

| Defining passage (chunk 7) | Rank |
|---|---|
| Meaning search | 5 (similarity 0.851) |
| Keyword search | not found |
| Fused, as sent | 6 |

Keyword search missed it because it requires every word of the question and the chunk never says
"RAGAS". Only one chunk in the library matched all of them (an ARES passage). The model's replies,
verbatim: with `answer@1`, "The sources do not provide information on how faithfulness is computed
in RAGAS."; with `answer@2`, `NOT COVERED:` with nothing after it. 2.5 scores recall@10 apart
from the answer, and this is its first case of good recall with a bad answer.

**What causes it (tested 2026-12-07, `answer@3`, temperature 0, each model on its own).** The
source header already carried the paper's title and section.

| What was sent | gpt-oss-120b | gpt-oss-20b | qwen3.8-27b |
|---|---|---|---|
| The formula chunk alone, as sent | answers | answers | answers |
| Alone, header without title or section | answers | answers | answers |
| Alone, fraction repaired (`F = \|V\|/\|S\|`) | answers | answers | answers |
| All ten, as sent | **refuses** (twice) | answers | answers |
| All ten, formula chunk moved to first | **refuses** | not run | not run |

So it is not the header, the flattened fraction or the chunk's place: `gpt-oss-120b`, the first
model in the chain, refuses when the other nine passages are there too. Why those nine put it off
is not known. 2.5 can compare 5 against 10 passages and a higher `reasoning_effort` on this case.

## 3c. Busy or out for the day (D36)
A 429 is classified by Groq's `retry-after` header first: up to 60 s is "busy", longer is "out for
the day". Without a usable header the message decides ("per minute" or "per day"). If neither can
be read it counts as the **day's** limit, with a warning in the log: a wrong "busy" invites charged
retries all day, a wrong "paused" costs nothing.

When every model is aside and the shortest **busy** wait is 20 s or less (`LITLENS_BUSY_WAIT_S`; 10 s until 2026-12-08),
the client waits and tries once more inside the request, so the student only gets a slower answer.
Day limits and outages are never waited for. `provider_busy` says "LitLens is busy. Try again in a
minute."; `provider_exhausted`, only when **every** model is out for the day, is the shared paused
message. A refused question stays charged (ADR 0018), so a busy refusal still costs one.

**Seen against real 429s (2026-12-07).** Groq sent `retry-after` of 15 to 18 s on per-minute
limits (tokens a minute; for qwen, **input** tokens a minute, 7,000). The client moved to the next
model each time, and when all three were aside it refused as busy without sleeping, because every
wait was over the 10 s then allowed, so the default was raised to 20 s. The wait-and-retry path has
still not run against real Groq.

## 4. Settings and limits
`reasoning_effort: low`, an output cap (`max_output_tokens`, 800) and `max_source_chars` (18,000 then; 21,000 since 2026-12-28)
bound cost. The prompt is versioned (`answer@4`; versions 1 to 3 stay registered, unchanged) and its
stamp is saved with each answer.

## What this does not prove
The checker proves a citation **exists** and a quote is **verbatim**. It does **not** prove the
cited passage supports the claim: faithfulness is 2.5's evaluation. The "not covered" note is shown
apart and unchecked, so it is the one piece of model text that reaches the student without a
check; it is short, quote-free, citation-free, and labelled only as missing from the passages found.
Since 2026-12-08 the screen shows it only with a "can't find this" refusal, never under an answer,
because on real runs it mostly named details nobody asked about. The API still sends it either way.
The numbers above are from `answer@2`; the next section has `answer@3` and `answer@4`.

## `answer@3` and `answer@4` on real Groq (2026-12-07, back to back, one run each)
Seven questions on five RAG papers, then one on "Attention Is All You Need" alone.
`answer@4` adds one line: never complete a method with a well-known detail the sources do not state.

| Question | `answer@3` | `answer@4` |
|---|---|---|
| RAG's two components | answered | answered |
| Self-RAG reflection tokens | answered | answered, 1 removed (no citation) |
| RAGAS metrics | not found (retrieval: the RAGAS passage naming them was not sent) | not found |
| ARES synthetic data | **unverified**, 3 removed: one citation at the end of the paragraph | answered |
| ARES and PPI | answered | answered |
| RAGAS faithfulness | answered (by qwen) | answered (by qwen) |
| Position in context | busy, then answered | busy, then answered |
| Attention: causality and inference | answered | busy, then answered, 1 removed (no citation) |

Neither version added "selects the most likely token" to the Attention answer. One run each cannot
show that the new line is what prevents it.

**The note is not reliable.** It has named things the question did not ask ("the specific LLM model
used for extraction", "exact numerical schedule of learning-rate warmup", "quantitative magnitude
of the accuracy change"), although the prompt says to write it only for what is asked.

Keyword matches in the library for the seven questions, in the order above (D34: every word must
match): 0, 20, 1, 5, 5, 1, 1; the Attention question, 0.

## Real run (local, real Groq, five papers, `answer@2`)
Seven questions, 21,664 tokens in and 975 out in all: 2.5K to 3.6K in and 97 to 208 out per
question, first word in 0.6 to 1.2 s, total 0.6 to 1.4 s, 1 to 7 of 10 passages cited, paced 25 s
apart to stay under the 8,000-tokens-a-minute limit.

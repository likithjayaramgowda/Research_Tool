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

**"Not covered" is its own field.** The prompt asks for it on a final line that starts
`NOT COVERED:`. It is parsed out before sentences are split, and returned as `not_covered`, shown
apart from the answer in neutral colours and never with a chip. It is dropped (not shown) if it is
longer than 300 characters, contains quotation marks or carries a citation marker, because a note
that does any of those is making claims. A tag with nothing after it still counts as "not
covered". If it is all the model wrote, the student sees the "I can't find this in your papers"
refusal plus the model's words; that is an answer, not an `unverified` failure. It is not saved
with the answer (the saved format has no place for it).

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
The one "not found" (how RAGAS computes faithfulness) is probably a **retrieval** miss: the passage
that defines it exists (RAGAS paper, chunk 7, "Faithfulness We say that th...") and an earlier run
answered this question from it, but I did not check whether it was among the ten sent this time.
2.5 should measure retrieval recall separately from answer quality.

## 3c. A short wait is not the daily limit
Groq's 429 says which limit it is in its message ("tokens per day (TPD)" and so on). A per-minute
limit, easy to hit in a quick run because one question is about 3,000 of the 8,000 tokens a minute,
is now `provider_busy`: "LitLens is busy. Try again in a minute." Only when **every** model in the
chain is out for the day is it `provider_exhausted` (the shared "paused" message). A limit whose
message cannot be read counts as per-minute. As before, a question that is refused after being
charged is not refunded (ADR 0018), so a busy refusal still costs one question.

## 4. Settings and limits
`reasoning_effort: low`, an output cap (`max_output_tokens`, 800) and `max_source_chars` (18,000)
bound cost. The prompt is versioned (`answer@2`; `answer@1` stays registered, unchanged) and its
stamp is saved with each answer.

## What this does not prove
The checker proves a citation **exists** and a quote is **verbatim**. It does **not** prove the
cited passage supports the claim: faithfulness is 2.5's evaluation. The "not covered" note is shown
apart and unchecked, so it is the one piece of model text that reaches the student without a
check; it is short, quote-free, citation-free, and labelled as what the papers do not cover.

## Real run (local, real Groq, five papers, final run)
Seven questions, 21,664 tokens in and 975 out in all: 2.5K to 3.6K in and 97 to 208 out per
question, first word in 0.6 to 1.2 s, total 0.6 to 1.4 s, 1 to 7 of 10 passages cited, paced 25 s
apart to stay under the 8,000-tokens-a-minute limit.

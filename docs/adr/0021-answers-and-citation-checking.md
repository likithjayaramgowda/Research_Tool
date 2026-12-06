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
`quote_not_found`, `unbalanced_quote`.

**What happens to a failing sentence:** it is **removed and counted**, never shown with a
citation. The answer says how many were removed. The answer becomes a refusal (`unverified`)
when no cited claim survives, or when more than half of the sentences fail. The one uncited
sentence allowed is a short gap note beginning "The sources do not…" (no "but", no ";", no
brackets), shown as a note without chips.

## 4. Settings and limits
`reasoning_effort: low`, an output cap (`max_output_tokens`, 800) and `max_source_chars` (18,000)
bound cost. The prompt is versioned (`answer@1`) and saved with each answer.

## What this does not prove
The checker proves a citation **exists** and a quote is **verbatim**. It does **not** prove the
cited passage supports the claim. Faithfulness is 2.5's evaluation. The gap-note exception is the
one place unchecked text can reach the student.

## Real run (local, real Groq, five papers)
Six answers: 3 to 5 sentences each, 2.5K to 3.5K tokens in, 76 to 236 out, first word in 0.6 to 1.2
s, 1 to 5 of 10 passages cited. Two of six were refused as `unverified`; a seventh hit the
provider's limit (`provider_exhausted`). Too few for a rate; 2.5 measures it properly.

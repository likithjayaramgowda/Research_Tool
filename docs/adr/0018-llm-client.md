# 18. The language-model client: a fallback chain over Groq, with streaming and typed answers

Date: 2026-12-06
Status: Accepted (slice 2.2). Chat (2.3) and the evaluation harness (2.5) are built on it.

## Context
Every user-facing answer comes from Groq (D5). Its free plan gives each model its own quota, and
the quotas are small and shared by every visitor and by the weekly evaluation run (D24). So the
client has to expect refusals, spread load across models, answer quickly (time to first token
matters more than total time), and never show a student a provider's raw error (open item 8).

## Checked on 2026-12-06 (Groq's own pages: console.groq.com/docs/rate-limits, /models, /structured-outputs, /deprecations)
| Model | Status | Requests/min | Requests/day | Tokens/min | Tokens/day |
|---|---|---|---|---|---|
| `openai/gpt-oss-120b` | Production | 30 | 1K | 8K | 200K |
| `openai/gpt-oss-20b` | Production | 30 | 1K | 8K | 200K |
| `qwen/qwen3.8-27b` | Preview | 30 | 1K | 8K | 200K |

* The decision log's list was right. Llama 3.1 8B and 3.3 70B shut down on 2026-08-16, and
  `qwen3.6-27b` on 2026-09-14, so they are not in the chain.
* The rate-limits page does not label which plan its table describes; the numbers match what the
  decision log recorded for the free plan. **Confirm on `console.groq.com/settings/limits`.**
* No announced change to the free limits was found. (Third-party blogs claim a cut on 14 December
  2026; Groq's own pages say nothing, so it is not relied on.)
* Headers: `retry-after` (seconds, only on a 429), `x-ratelimit-remaining-requests` and
  `x-ratelimit-reset-requests` (per **day**), `x-ratelimit-remaining-tokens` and
  `x-ratelimit-reset-tokens` (per **minute**). Reset times look like `2m59.56s`.
* JSON-schema output with `strict: true` works on all three chain models. **Streaming and
  structured output cannot be combined** (Groq says so): typed answers are not streamed.

## Decision
Code: `packages/core/src/litlens_core/llm/`. The API builds it in `api/app/llm.py`.

* **Provider interface.** A `Provider` turns one `Request` into a `Completion` or a stream of
  `Delta`s, raising only our own errors. `GroqProvider` is the one user-facing implementation.
  The client (`LLMClient`) knows nothing about Groq, so tests use a scripted fake, and the
  evaluation harness uses the same class and code path (D24d).
* **Chain order: `gpt-oss-120b`, `gpt-oss-20b`, `qwen3.8-27b`.** Best first, but the preview model
  last: Groq withdraws previews (it did with Qwen 3.6 three months ago), and each model has its own
  200K tokens a day, so the order only decides who answers first. gpt-oss is told to think "low":
  thinking tokens count against the 8K-a-minute limit. Qwen's setting is not verified, so none is sent.
* **Fallback and back-off.** A model that refuses (429) is put aside for the `retry-after` it
  gave, and the next model is tried. After a good call, headers that say the model is nearly out
  (no requests left, or under 600 tokens in the minute) put it aside until the reset, so it
  refuses less. If every model is aside and the soonest comes back within 3 seconds, the client
  waits **once**; otherwise it stops at once rather than leave a student on a spinner. An outage
  (5xx, timeout, network) puts a model aside for 5 seconds. A rejected request (400, 401) is a bug,
  not a quota problem, and is never tried on another model.
* **Streaming.** `client.stream(prompt)` yields text as it arrives. A limit or outage before the
  first word moves to the next model unseen; after the first word nothing can be taken back, so
  a broken stream is an error, not silently cut text. The result (model, prompt version, tokens)
  is available once the stream ends, and time to first token is recorded on the stream.
* **Typed answers.** `client.structured(prompt, PydanticModel)` sends the model's JSON schema
  (strict), validates the answer again with Pydantic, and retries **once** with the problem
  pointed out; a second failure is `InvalidOutputError`. Tokens of the failed attempt still count.
* **Versioned prompts** (`prompts.py`): every prompt has an id and a version, `Prompt.stamp` is
  `"id@version"`, and every `LLMResult` carries the model and that stamp, which generated rows
  store (R15). Published versions are never edited; a change is a new version.
* **One HTTP client per process** (`httpx2`, keep-alive), so the TLS connection is reused
  (open item 15). `httpx2.alias_httpx()` runs when the package is imported, before anything
  imports `httpx`, so Langfuse tracing (4.2) will see the calls.
* **Gemini** exists only as `llm/local.py`: refused unless `LITLENS_LOCAL_LLM=1`, never exported
  from the package, and a test fails if anything under `api/app` imports it.

## Provider exhaustion: its own code, the same user path
When every model is out of quota the client raises `ProviderExhaustedError`, and the API answers
`429 provider_exhausted`. **Chosen over reusing `ceiling_reached`:** the student sees the same
thing either way (live questions wait; precomputed demo answers keep working, D24c), so the web
app can use one path for both. But the causes differ and we tune them differently: `ceiling_reached`
means our own counter did its job; `provider_exhausted` means the provider ran dry anyway, which
is evidence the ceiling is set too high or the weekly evaluation ate the budget (open items 6, 8).
Two codes keep that visible in logs and in the numbers. Other failures (an outage, a rejected
request, broken output) are `503 provider_unavailable`; no provider text ever reaches a student.
**Decided by the owner (2026-12-06):** the web app shows one shared sentence for both codes, and
the codes stay distinct in logs. **No refund** when a question is exhausted: a refund callable
from a user's session would be a quota hole, and exhaustion should be rare because the global
ceiling sits below Groq's budget.

## Consequences and weaknesses
* Each process remembers its own "aside" times. On Vercel several instances can each find out
  about a limit by being refused once. Cheap at this scale; a shared store would fix it.
* The 8K tokens a minute is the tightest limit: one long retrieval prompt can use most of it,
  and the client cannot know a request's cost before sending it. Chat should keep prompts small.
* The qwen reasoning setting is unverified; it has not been exercised against Groq.

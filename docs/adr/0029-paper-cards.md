# 29. Paper cards: made on request, in the API, checked in code

Date: 2026-12-28. Status: proposed (slice 3.1, D43). Awaiting the owner's approval of the sample
cards in `docs/demo/cards-sheet.md` before anything goes to hosted.

## Context

A paper card sums up one paper in five fields (question, method, data, findings, limitations), each
a sentence or two from that paper with citations that open the highlighted passage. A card is a
model-written claim about a paper, so it gets the same distrust as an answer.

## Decisions

1. **On request only.** "Make card" per paper, "Make the missing cards" per topic. Automatic cards
   for a full 30-paper library would spend most of one model's daily quota, which live questions share.
2. **In the API, not the worker** (amends Architecture v1). A card is one short model call, like a
   question, so it needs the student's token and the same busy and quota handling, not a queue.
3. **Cost.** `record_usage('paper_card')`: 10 a day signed in, 0 for demo sessions, weight 2 on the
   global ceiling (`quota_settings.paper_card_weight`). Charged once before the model call; no refunds
   (ADR 0018), even when every field comes back empty. It shares the one-question-in-flight slot.
   Remaining count is returned in `activity.paper_cards`.
4. **Passages.** A lead passage, plus the best hits per field from `hybrid_search` limited to that
   paper (8 candidates, 3 kept). Rules and tests: `litlens_core/cards/select.py`, `references.py`.
   - The lead is the passage under a section named Abstract, else the first passage that reads as
     prose (never an author list); the sample cards of 2026-12-28 showed that "first passage" is often
     front matter.
   - For every field but the limitations, passages outside appendices are preferred; an appendix is
     used only if nothing else was found. An appendix is found by heading: `Appendix`/`Supplementary`/
     `S2.1`, or a single letter ("A.1", "D Offline Indexing") that comes after a References or Appendix
     heading, or that starts a run of letters in order (A, then B or A.2) with no numbered or Roman main
     heading after it. Roman numerals before the References ("I. INTRODUCTION", "V. RESULTS") are main
     headings. Position after the References is never used on its own, because some journals print the
     Methods there. Known miss: RAGBench numbers its appendix "7.1 ..." after the references.
   - The limitations also get the first two passages under a heading that names limitations
     (Limitations, Threats to Validity, Future Work), because a search by meaning misses a section that
     only says what the limits are, and they are not kept out of appendices for the same reason.
   - A passage that is mostly bibliography entries is never sent, whatever heading it sits under
     (`looks_like_references`: most 20-word windows hold an entry ending such as "ApJ 886, 142 (2019)",
     an arXiv number or a DOI, and few everyday words; prose with citations, author lists and half-and-
     half passages are not matched). The worker now also flags such passages for new papers
     (`mark_bibliographies`); papers already stored are not changed.
   The five search phrases are fixed, so their vectors are shipped as constants
   (`litlens_core/cards/vectors.py`, made by `scripts/embed_card_phrases.py`); a test checks the model
   name and a digest of the phrases. Deduplicated and cut at 18,000 characters.
5. **One structured call**, prompt `card@2` (card@1 made the first sample cards and is kept),
   validated by Pydantic: each field is null or a list of
   sentences with source numbers. `structured()` gained a `max_tokens` argument (1,000 for cards).
6. **Checks in code** (`litlens_core/cards/check.py`): the answer checks (a sentence cites something,
   a real source number, quoted words present), plus every number in a sentence must appear in a
   passage it cites. A limitation must also carry an exact quote of at least three words, which the
   existing quote check verifies: it does not prove the passage calls it a limitation, but lets a
   reader judge at a glance. The prompt says a limitation is only a weakness, a restriction in scope
   or future work the passage itself presents (a robustness check or a weaker result for one group
   is a finding), and to leave the field empty if unsure. It also says who did what (a baseline's or
   another system's setup, or a prompt example in an appendix, is not the authors' method) and to keep
   scope and conditions (what holds for one case, dataset or assumption is not made general); no word-matching check, because it would
   drop real limitations that use other words. Failing sentences are removed; a field with none left is empty. If every field is
   empty nothing is saved and the reply says so.
7. **Saving** with the student's own token. Owner-only insert and update policies on `paper_cards`
   (`private.owns_collection(private.paper_collection(paper_id))`): never the demo collection, never a
   demo session. One card per paper (`on_conflict=paper_id`): a remake replaces it only after passing.
8. **Stored shape.** The text columns hold each field's sentences joined; the existing `citations`
   column holds `{field: [{"text", "chunks": [ids]}]}`, so each sentence keeps its own citations.
9. **Make the missing cards** runs in the browser, one card at a time, with progress and a Stop that
   finishes the card in flight. It waits and retries on `provider_busy` and `question_in_flight`, and
   stops the run, with a message, when the allowance or ceiling is spent. Cards already made stay.

## Consequences

- Deleting a paper deletes its card (foreign key, tested). The account download and privacy page
  include cards.
- A card can still be wrong in ways the checks cannot see (a true sentence about the wrong thing).
  The label says so, and the highlighted passage is one click away.
- The demo shows the Paper cards tab only for a topic with published cards, which a person reads first.
- Not yet verified: Groq's strict structured output with this schema (nullable fields) had not been
  run against the real service when this was written.

## Addendum, 2026-12-30: the second-model support check was measured and not adopted

Measured on the 75 card@2 sentences against the owner's verdicts (19 to remove, 56 to keep), rule
fixed beforehand (catch at least 10 of 19, wrongly remove at most 6 of 56): gpt-oss-20b caught 5 and
wrongly removed 7; qwen3.8-27b caught 13 and wrongly removed 8. Neither passes, so no check is wired
into `api/app/cards.py` and no second round was run on the same 75. `cards/support.py` and the
measuring scripts stay in the repo, unused by the API, so the measurement can be repeated. card@3
(the tightened prompt) stands on its own; the six drafts are in `docs/demo/cards-final-sheet.md`.
Of the one clear error in the six drafts (RAGBench Data 1: train/dev/test counts read as documents
and queries), qwen3.8-27b flagged the sentence, though for a different reason (it said the number
of component datasets was not in the cited passages), and gpt-oss-20b did not.

## Addendum, 2026-12-31: the second model as a warning on a student's card, and the demo cards

**The removal rule failed and stays failed.** The measurement above is the decision: neither model
may take a sentence out. Nothing was tuned afterwards.

**What it does instead.** After the code checks, one more call to qwen3.8-27b reads every sentence
with only the passages it cites. A sentence it doubts stays on the card with a note, "Check this
one:" and its reason cut to one line (140 characters), in grey, not in yellow (D17: yellow means
evidence only) and not in red (errors only). The note lives inside the card's `citations` column
next to the sentence it belongs to. The call sits inside the same charge and the same
one-in-flight slot as the writer, so there is still one `paper_card` charge and no second
allowance. Its tokens are tallied with the card's. Its input is capped at 16,000 characters (qwen
takes 7K input tokens a minute); a card too big for one call is saved unchecked.

**When it cannot run** (busy, out of quota for the day, withdrawn preview model, bad answer, a
sentence it gave no verdict for) the card is saved all the same with `checked = 'none'` and the
page says "Not double-checked." A warning must never cost a student a card they were charged for.

**`paper_cards.checked`** says who looked: `none`, `model` (every sentence got a verdict) or
`person` (the owner read every sentence: the demo cards). A demo card shows "Written by AI,
checked by a person" and never a warning, even if a note were somehow stored on it.

**`paper_card_weight` stays 2.** Real counts from the 2026-12-30 night run: the writer used
4.5K to 6.3K tokens a card (average 5.3K, six cards), the check about 2.9K (2.4K to 3.5K, six
cards, one call each). About 8.3K a card against about 5K a question is 1.7 questions, so 2 is
right and no longer generous. The check runs on qwen, which is also the last model the answers
fall back to; each Groq model has its own 200K tokens a day. 50 cards a day (the ceiling of 100)
would use about 150K of it. A day that spends it saves cards "Not double-checked" and loses fallback
capacity for answers, not cards.

**Demo cards.** 10 cards, 51 sentences, chosen by the owner's reading: card@2 for Making RALMs
Robust (4), Ragas (5), SelfCheckGPT (9), Who Validates (7), RAGBench (4) and Seven Failure Points
(3), because card@2 kept more useful fields for the last two; card@3 for ARES (5), Dense X (5),
RAGChecker (5) and Self-RAG (4). Each is stored with the prompt version that wrote it.
`scripts/demo_cards_publish.py` stops unless the set is exactly 51 sentences, and writes all ten
in one statement that fails unless exactly ten rows change.

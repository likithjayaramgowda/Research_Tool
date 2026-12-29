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
4. **Passages.** A lead passage, plus the top 3 per field from `hybrid_search` limited to that paper.
   The lead is the passage under a section named Abstract, else the first passage that reads as prose
   (never an author list); the sample cards of 2026-12-28 showed that "first passage" is often
   front matter. For the method, 8 candidates are taken and passages outside appendices are preferred;
   an appendix is found by its heading (`Appendix`, `A.1`, `S2.1` …) and the passages after it, never by
   sitting after the References, because some journals print the Methods there. Rules and tests:
   `litlens_core/cards/select.py`. The limitations field also gets the first two passages under a
   heading that names limitations (Limitations, Threats to Validity, Future Work), because a search by
   meaning does not find a section that only says what the limits are. The five search phrases are fixed, so their vectors are shipped as constants
   (`litlens_core/cards/vectors.py`, made by `scripts/embed_card_phrases.py`); a test checks the model
   name and a digest of the phrases, so changing either without regenerating fails. Deduplicated and
   cut at 18,000 characters.
5. **One structured call**, prompt `card@2` (card@1 made the first sample cards and is kept),
   validated by Pydantic: each field is null or a list of
   sentences with source numbers. `structured()` gained a `max_tokens` argument (1,000 for cards).
6. **Checks in code** (`litlens_core/cards/check.py`): the answer checks (a sentence cites something,
   a real source number, quoted words present), plus every number in a sentence must appear in a
   passage it cites. A limitation must also carry an exact quote of at least three words, which the
   existing quote check verifies: it does not prove the passage calls it a limitation, but lets a
   reader judge at a glance. The prompt says a limitation is only a weakness, a restriction in scope
   or future work the passage itself presents (a robustness check or a weaker result for one group
   is a finding), and to leave the field empty if unsure; no word-matching check, because it would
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

# Slice 3.1: paper cards and the comparison table

Save this prompt in `docs/prompts/`. Read `docs/requirements-and-decisions.md` first (R7, D20, D22, D24, D32, D35, D36, D43).

## Part 0. Close the last experiment (do this first)
1. Push `experiment/per-paper-places` and never merge it. Main keeps 5 places per paper. Commit `evals/results/places-per-paper.md` to main with a short "not adopted" note.
2. **Check the source cap at today's setting.** `MAX_SOURCE_CHARS` (18,000) has a comment saying ten chunks always fit. A chunk can be 510 tokens, so ten can pass 20,000 characters, and `fit_sources` then drops the lowest-ranked ones without a trace. Over the 60 golden questions and 19 published questions, with today's search and top 10: how many lose at least one passage, how many passages, and is any of them a gold passage that recall counted as found? No Groq.
   - If none is cut: correct the comment and leave the cap.
   - If any is cut: raise the cap just enough for ten chunks to fit, check that the largest prompt still fits 8,000 tokens a minute and qwen's 7,000 input, and log a count whenever the cap drops a passage. This fixes a bug, it isn't a new experiment. Don't touch ranking.

## What a paper card is
One card per paper, five short fields: **question, method, data, findings, limitations**. Each field is one or two sentences from that paper only, with citation chips that open the highlighted passage, as answers do. A field the passages don't support stays empty and says "Not found in the passages LitLens read." Never fill a gap (D20). "Limitations" means limitations the authors state, not ones the model thinks of.

## Decisions
1. **Made on request, never automatically.** "Make card" on a paper; "Make the missing cards" for a topic.
2. **Runs in the API, not the worker.** The API already has the Groq client, busy handling and the student's own token, and it needs no new secret on Modal.
3. **Cost.** A new `paper_card` kind in `record_usage` (no new privileged function): 10 a day signed in, 0 for demo sessions, weight 2 against the global ceiling. Charged once, before the model call, no refunds (ADR 0018). It shares the one-question-in-flight slot. Remaking a card costs another one. Return the remaining count in `activity`, like the others.
4. **Which passages it reads.** The paper's first searchable chunk, plus the best few passages for each field from `hybrid_search` limited to that paper. The five search phrases are fixed, so embed them once and ship the vectors as constants with a test that they match the embedder's model; a card then costs no embedding calls. Remove duplicates and stay within the source cap.
5. **Output.** One structured call through the existing client, prompt `card@1`, validated with Pydantic: each field is null or a list of sentences, each with its source numbers.
6. **Checks in code, reusing the answer checks:** every sentence cites a passage that was sent, and quoted words match it. New for cards: every number in a sentence must appear in a passage it cites. Remove sentences that fail; a field with none left becomes empty. If every field is empty, save nothing and say so.
7. **Saving.** With the student's own token, as messages are. Add owner-only insert and update policies on `paper_cards`: only for papers in their own collection, never the demo, never for demo sessions. The table and its `citations` column already exist. One card per paper, replaced only after the new one passes its checks.
8. **"Make the missing cards"** runs one at a time from the browser, shows progress, can be stopped, waits on `provider_busy`, and stops with a clear message when the allowance runs out. Cards already made stay.

## Screens
- **Paper cards tab** (it exists with sample data): the current topic's cards, and a "Make card" button for papers without one.
- **Comparison table:** one row per paper, columns for the five fields plus year. Papers without a card show the button. Keep the first column in place while scrolling sideways; on a phone show stacked cards instead of a squeezed table. Chips open the source drawer.
- Label: "Written by AI from this paper. Check the highlighted passage before you rely on it."
- Yellow is for citations only (D17). New visible text goes through `draft()` (D29). Remove the sample-data notice.
- **Demo:** if a topic has no published cards, hide the tab. Never show invented sample data on a public page.

## Also update
Account data download (include cards), the privacy page, `/how-it-works`, and an ADR. Deleting a paper already deletes its card; add a test.

## Tests
Isolation: another student, a demo session and the demo collection for read, insert and update. Quota: a race test for `paper_card`. Checks: uncited sentence, wrong source number, a number not in the cited passage, an all-empty card. Browser: make, remake, empty field, allowance spent, busy. Mutation-test the two policies, the quota and the number check, in a worktree.

## Order and stopping points
1. Build and test locally. No Groq in the daytime.
2. **One night job:** cards for 3 demo papers, one per topic, written to `docs/demo/cards-sheet.md` with each sentence and its full cited passages. Include the real token counts per card.
3. **Stop and report**, with that sheet and screenshots (light, dark, phone). Nothing from the cards slice goes to hosted or main before approval. Part 0 does not have to wait: release it on its own, through a green branch.

After approval: migration to hosted first (D32), release, then cards for the 10 RAG demo papers, which a person reads before they are published.

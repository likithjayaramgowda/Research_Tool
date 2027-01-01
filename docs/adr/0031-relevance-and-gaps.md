# 31. Relevance and research gaps: on request, judged by a model, checked in code

Date: 2027-01-01. Status: proposed (slices 3.2 and 3.3, R8). Nothing is on hosted or main.

## Context

The student writes what they are researching. LitLens then says how well each paper fits it
(relevance), what each paper's authors say is left open (stated gaps), and suggests ideas from those
gaps. All three are model-written claims about papers, so they get the distrust answers and cards get.

## Decisions

1. **On request only, never automatic.** A full 30-paper library would spend a model's daily quota
   that live questions share. Saving the topic text checks nothing.
2. **In the API, not the worker** (as ADR 0029): short model calls that need the student's token.
3. **Relevance.** Labels Relevant / Partly / Not relevant with a reason of one or two sentences. One
   call judges up to four papers (`relevance@1`). Passages per paper: its lead plus the three best
   matches for the topic text, from that paper only. The card is never evidence. A code check removes
   a verdict whose citation is not from the paper judged (`wrong_paper`), whose quote or number is not
   in the passage, or whose "Not relevant" reason claims something about the whole paper (`overclaim`):
   the model saw a few passages only, and the page says so under every "Not relevant".
4. **Stale verdicts.** A verdict stores the topic text it was made for. If the text changes, the page
   says "Checked against an earlier topic" and offers a re-check. Nothing is silently re-run.
5. **Stated gaps.** Per paper (`stated-gaps@1`), from passages under Limitations, Future work,
   Discussion and Conclusion headings, then two fixed phrases searched with the card's limitations
   vector (no embedding call). A gap is an exact quote of 6 to 40 words that contains a gap cue, plus a
   label of at most ten words with no number and no claim of absence. At most five per paper. An empty
   result is saved and says so.
6. **Ideas.** Per topic (`gap-ideas@1`), needing the stated gaps of at least three papers. Quotes go to
   the model round-robin across papers so one paper cannot fill the prompt. Code checks that every
   quote exists, that an idea rests on at least two different papers (counted by code, not claimed by the
   model), that it does not claim absence ("nobody has", "no study"), and that its numbers come from its
   quotes. Ideas are shown under "Ideas suggested by LitLens, not by the authors" with the line "Based
   only on the papers in this topic. Others may already have worked on this. Check before you rely on it."
   They are saved with the ids of the ready papers they used; a changed set says "based on an earlier set".
7. **"Check this idea" stays hidden** until Gap Check (slice 3.4) exists (`GAP_CHECK_BUILT`).
8. **Cost.** `record_usage('relevance')` 10 a day and `record_usage('gaps')` 12 a day, weight 1, 0 for
   demo sessions, sharing the one-in-flight slot, no refunds (ADR 0018). Each call is charged once
   before the model call.
9. **Storage.** `relevance` (existing table) and two new owner-only tables, `stated_gaps` (one row per
   paper, at most five items) and `gap_ideas` (one row per topic). `collections.research_topic` becomes
   writable by its owner, limited to 500 characters. All are in the account download and are deleted
   with the paper or topic. The migration also restates `daily_allowance` and `record_usage`, so it
   must be dated after the cards and Find papers migrations and merged with their branches.

## Rejected

- Automatic checking on upload: quota.
- Letting the model say "no study has done this": the page only ever read a few passages.
- A numeric relevance score: it looks more exact than a few passages allow.

## What would change this

If the second-model support check (ADR 0029) is ever adopted for cards, it should also cover stated
gap labels. The owner's read of `docs/demo/gaps-sheet.md` decides whether the demo shows any of this.

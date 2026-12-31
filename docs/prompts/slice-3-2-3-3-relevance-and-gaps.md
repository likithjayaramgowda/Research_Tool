# Slice 3.2 + 3.3: relevance to the topic, and research gaps

Save this prompt in `docs/prompts/`. Read `docs/requirements-and-decisions.md` first (R6, R8, D20, D22, D24, D35, D36, D43).

**Order:** the cards release comes first, then the Find papers rebase. Start this in a worktree on `feat/relevance-gaps`, based on the cards code. Rebase once both are on main. Write the migration last, because it also changes `record_usage`, and date it after theirs. No Groq in the daytime.

## Part A. Relevance (R8)
The student writes what they are researching for a topic (`collections.research_topic` exists). LitLens then says how well each paper fits.

1. **Labels:** Relevant, Partly, Not relevant. Each has one or two sentences of reason with citation chips. The table `relevance` exists, one current verdict per paper.
2. **Which passages:** the abstract (or first prose chunk) and the 3 best passages for the topic in that paper. Reuse the card selection code. If the paper has a card, don't use it as evidence: cards are AI-written, only the paper's passages count.
3. **Calls:** up to 4 papers in one call, prompt `relevance@1`, typed output. Never mix passages between papers: check in code that every citation belongs to the paper being judged.
4. **"Not relevant" says only that the passages read don't show a link.** It must not claim the whole paper has none. Word the reason that way.
5. **Changed topic:** old verdicts show "Checked against an earlier topic" and a button to check again. The old topic text is stored with each verdict.
6. **Run on request:** "Check papers against my topic", with progress, Stop, busy and allowance messages as in "Make the missing cards".
7. **Show it** as a label on each paper in the library and as a column and filter in the comparison table. Never colour alone: always the word. Not yellow (D17).

## Part B. Research gaps (R6a and R6b)
**B1. Stated by the authors**
- For each paper, collect limitations, open questions and future work the authors write themselves. Look first under headings such as Limitations, Future Work, Discussion and Conclusion, then use the fixed limitation and future-work search phrases.
- **Show the authors' own words:** a short exact quote, checked by the existing quote check, plus a plain label of at most 10 words. No other AI wording. A sentence that only reports a result is not a gap.
- Nothing found: "No stated gaps in the passages LitLens read."

**B2. Suggested by LitLens**
- One call per topic, at least 3 papers with stated gaps. Input: only the checked quotes from B1, with their papers. Output: up to 5 ideas, each with a one-sentence idea, why it follows, and quotes from **at least 2 different papers**. Code checks both the quotes and the paper count, and drops ideas that fail.
- Always under the heading "Ideas suggested by LitLens, not by the authors", with this line: "Based only on the papers in this topic. Others may already have worked on this. Check before you rely on it."
- Never say "nobody has studied", "no research exists" or anything like it. Add a code check for such wording.
- Each idea gets a "Check this idea" button that is hidden until Gap Check (3.4) exists.

**Storage:** two small tables, stated gaps per paper and ideas per topic, owner-only like cards, with model, prompt version and a snapshot of the paper ids. If papers are added or removed later, say the ideas are based on an earlier set.

## Limits
New kinds in `record_usage`, no refunds, sharing the in-flight slot, 0 for demo sessions: `relevance` (one call of up to 4 papers) 10 a day, `gaps` (one paper's stated gaps, or one topic's ideas) 12 a day. Weight 1 each. Propose other numbers if the real token counts say so. Race tests for both.

## Screens
A "Research gaps" tab with the two parts clearly separate, authors first. The topic box sits at the top of the library with one line of help. Light, dark and phone. The demo hides relevance and gaps until there is reviewed content. New text through `draft()` (D29).

## Also
Account download, privacy page, `/how-it-works`, one ADR, isolation tests for the new tables and policies. Mutation-test the policies, quotas, the "citation belongs to this paper" check and the "two different papers" check.

## Night job, after the build is green
On the 10 RAG papers, within the rolling cap:
- Relevance against this topic: "Judging automatically whether a RAG system's answers are faithful to its sources, with little human labelling". Do it a second time against "How remote work affects city centres", where nothing should be relevant.
- Stated gaps for all 10, then the ideas.
- Write `docs/demo/gaps-sheet.md` with every label, reason, quote and idea beside its full passages, a tick box, and real token counts. No verdicts in the sheet. Put yours in a separate file.

Push, get CI green, then stop and report. Nothing goes to hosted or main.

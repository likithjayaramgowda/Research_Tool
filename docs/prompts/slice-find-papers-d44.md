# Slice: Find papers (D44)

Build this in the daytime on a new branch `feat/find-papers` from main. Don't touch the cards night job, its branch or its local database: use a worktree, and if both need local Supabase at the same time, the night job wins. No Groq is needed here. Save this prompt in `docs/prompts/`.

## What the student gets
In a topic, "Find papers": type a subject, see results, add a paper or open it at its source. In the library, "Similar papers" on a paper. Results are never used to answer questions. Only papers in the topic are.

## Sources, one interface
| Source | Job |
|---|---|
| OpenAlex | Main search |
| arXiv | Fallback search when OpenAlex fails or its daily budget is spent. Details for arXiv papers |
| Semantic Scholar | Similar papers |

- One `PaperSource` interface in core with a common result: title, authors, year, abstract, venue, DOI, arXiv ID, licence, source link, PDF link. Missing values stay empty (D20). CORE and PubMed Central must be addable later without changing callers.
- **Check each API's current docs before coding** (limits, prices, terms, required attribution) and list what you found with links. Known on 2026-12-29: OpenAlex gives $1 of usage a day with a free key, a search costs $0.001, and a PDF from its content service costs $0.01. arXiv allows one request every 3 seconds on one connection, for all our machines together.
- **Same paper from two sources:** merge by DOI, then arXiv ID without its version, then normalised title plus year. Mark papers already in the topic.
- **Cache** results for a day in the database, keyed by source and normalised query, without the student's id.
- **arXiv's limit is for the whole site**, and Vercel runs many copies, so the gate must be in the database, not in memory. Prove it with a race test.
- Timeouts of a few seconds. If a source fails, use the fallback and say which source the results came from. If all fail, say so plainly.

## Adding a paper
Free to read is not the same as free to copy.
- **"Add to this topic"** only when the licence of the exact copy we download is CC BY, CC BY-SA or CC0. Unknown licence means no button. For arXiv papers confirm the licence with arXiv's own record, not only OpenAlex's.
- **Everything else:** "Open at source", with a line saying the student can download it there and upload it.
- Download on the server from a fixed list of hosts only (arXiv and OpenAlex's content service). Never fetch a link sent by the browser: the browser sends a result id, and the server looks up the link. Refuse redirects to other hosts and private addresses, stop at 20 MiB while downloading, and check that the file really is a PDF.
- Then use the existing upload path with the student's own token, so every limit applies: 30 papers, 50 MB, 40 a month per student, 100 a month for the site, 60 pages. Check them before downloading. No service-role key in the API (D22).
- Store the licence, source and source link with the paper. Fill authors and year from the source where empty, recording where they came from (D33).

## Limits and access
- A `paper_search` kind in `record_usage`: 20 a day signed in, 5 for demo sessions. A cached result still counts. It costs no Groq tokens, so it does not touch the global question ceiling.
- Demo sessions can search but not add. The button explains that adding needs sign-in.
- API keys: `OPENALEX_API_KEY` and `SEMANTIC_SCHOLAR_API_KEY`, server only, set by Likith in Vercel as secrets. Never log them or the search text. Build and test with recorded responses; the feature must work without the Semantic Scholar key by hiding "Similar papers".

## Also
Privacy page (search text goes to these services), `/how-it-works`, attribution where the terms ask for it, ADR, `docs/deploy.md` for the keys. New visible text through `draft()` (D29).

## Tests
Merging duplicates, licence rules (including unknown, NC and ND), fallback, cache, already in topic. Security: another host, a redirect, a private address, an oversized file, a file that isn't a PDF, a made-up result id. Isolation for new tables, quota race, browser tests for search, add, open at source, no results and all sources down. Mutation-test the licence rule, the host list and the quota.

## Stop and report
When it is built and CI is green on the branch, stop. Include screenshots (light, dark, phone) and three real searches with the number of results, how many can be added with one click, and response times. Nothing goes to hosted or main yet: cards release first, so date the migration after theirs.

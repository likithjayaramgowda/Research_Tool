# 17. Authors, year and title from arXiv when the paper prints its arXiv ID

Date: 2026-12-06
Status: Accepted. Name splitting (below) is a known weak spot, to be revisited with the citation pass.

## Context
Neither parser reports authors or year, and working them out from loose first-page text would be
guessing (D20). arXiv papers print their own ID in a margin stamp ("arXiv:2309.15217v2 [cs.CL]"),
and arXiv has a free official API (`export.arxiv.org/api/query?id_list=...`) that answers for that
ID. The owner agreed on 2026-12-06.

## Decision
* **When:** page one prints exactly one arXiv ID (new or pre-2007 form). Two different IDs mean a
  paper that cites another, so we do not know which is its own and we ask nothing.
* **Priority:** arXiv's authors and year replace the PDF's. arXiv's title is used only if the PDF
  gave none, and a title the student already has is never replaced. Everything else (journal, DOI)
  stays what the PDF showed. A value neither source has is not written (D20).
* **Provenance:** `papers.metadata_sources` (jsonb) records `"pdf"` or `"arxiv"` for each value
  found. A later run that finds less keeps the sources of the values it kept. Students can write
  only `title` (D31), so they cannot touch it.
* **Never fails a paper:** the call has a 5-second limit and any error, slow answer or odd XML is
  "no answer". The log carries the error type only. The request carries the ID and a fixed
  user-agent that names the worker and its public repository
  (`litlens-worker/0.1 (…; github.com/likithjayaramgowda/Research_Tool)`), so arXiv can tell who is
  calling. The repository address includes the owner's account name. Nothing about the student is
  sent: no user, paper text or key. One request per paper, within arXiv's asked-for rate.
* **Year** is the year of the first version (`published`), as arXiv's own citation uses.

## Name splitting: a guess, kept honest
arXiv lists each author as one string, "Given Family". Citation styles need family and given
separately. We take the **last word** as the family name and the rest as given. That is right for
most names and wrong for multi-word family names ("van der Berg", "de la Cruz"): every word is kept,
but the boundary is a guess.

So the name exactly as arXiv gave it is stored too, as `full`, beside `family` and `given`
(`authors[].full`; PDF-sourced authors have no `full`). A later citation pass can re-split from
`full` without fetching again. We rejected storing only the whole name in `family`: it makes APA and
similar styles print a wrong "Initials. Family" for everyone. What would change this: a name list or
the ORCID/Crossref data giving real splits.

## Filling in later (added 2026-12-07)
Metadata is written once, at processing. On production one paper had none because it was processed
before the worker that does the lookup was deployed: worker v1 went out at 10:48 UTC on 2026-12-06,
the paper was processed by 11:40, and v2, the first with the lookup, went out at 11:50.
`backfill.py` fills **only empty** authors, year and title for ready papers, reading the PDF's text
layer for the ID. It is a **dry run** unless asked to write (`--write`): it returns each paper's id
and the values it would fill, and logs only ids and field names. Chunks are not touched, so saved answers keep their passages. It is run by hand:
`uv run modal run -m litlens_worker.app::refresh_metadata` (locally:
`uv run python -m litlens_worker.local --refresh-metadata`). We rejected a schedule (it would spend
Modal credit re-reading papers arXiv will never know) and re-uploading (new chunk ids would orphan
saved citations).

## Consequences
* Needs one additive migration (`20261206120000_metadata_sources.sql`), applied to hosted before
  the code and worker that write it (D32).
* Adds a network call to the worker's last stage; at most 15 seconds (5 until 2026-12-08, when four of nine demo papers timed out), usually about 0.2 s.
* Only arXiv papers benefit. Other papers keep what the PDF shows, or nothing.

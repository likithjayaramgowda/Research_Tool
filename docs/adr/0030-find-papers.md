# 30. Find papers: three sources behind one interface, a signed cache, and downloads only from a fixed list

Date: 2026-12-30. Status: proposed (built on branch `feat/find-papers`; nothing is on hosted or
`main`). Slice D44.

## Context

Students want to find papers from inside a topic and add them to their library. The API has no
service-role key (D22), so everything it does for a student is done with that student's own token.
The sources have their own limits, and two of them are for the whole site, not for one student.

## Decisions

1. **One `PaperSource` shape in `litlens_core.papers`, three sources.** OpenAlex is the main search,
   arXiv is the fallback and the record for arXiv papers, Semantic Scholar finds similar papers and
   is never used to fetch a file. A result has the same fields whichever source gave it, and a missing
   value stays empty (D20). CORE or PubMed Central can be added by writing one more function that
   returns `PaperResult`s.
2. **Merging.** The same paper is joined by DOI, then arXiv ID without its version, then normalised
   title plus year. A paper already in the topic is marked and cannot be added again.
3. **The licence rule is one function.** A copy is kept only if the licence of the exact copy that is
   downloaded is CC BY, CC BY-SA or CC0. Unknown, NC, ND and "public domain" mean no button, only
   "Open at source". For an arXiv copy, arXiv's own record (OAI-PMH, format arXiv) decides; for
   OpenAlex's own copy, the licence OpenAlex gives for its best open location. It is looked up again
   when the paper is added, never taken from a cache or from the browser.
4. **The browser sends a result id, never an address.** The server looks the record up, builds the
   download address from ids, and fetches only from `arxiv.org`, `export.arxiv.org` and
   `content.openalex.org`, over https on port 443. It resolves the host itself, refuses any
   non-public address, connects to the address it checked, follows no redirect on its own (each
   redirect is checked like the first address, three at most), stops at 20 MiB and requires `%PDF-`.
5. **Adding uses the upload path with the student's token.** The paper row is created (the database
   triggers apply the 30-paper, 50 MB and monthly limits), the file is stored through a signed upload
   URL, and `complete` queues it. Nothing is stored if a step fails. The size is only known after
   the download, so the library is checked for room before it, and the exact size is checked by the
   database after it (see decision 9).
6. **The sources' own limits are kept in the database.** arXiv allows one request every three
   seconds for the whole site and Vercel runs many copies of the API, so `take_source_turn` hands
   out turns in one statement. A line longer than the caller will wait is refused (it reserves
   nothing), so a flood cannot lengthen it for everyone.
7. **A shared cache, protected by a signature.** Results are kept for a day, keyed by source and
   normalised query, with no student id. Any signed-in session may write a row (the API holds no
   privileged key), so a row is believed only if its HMAC checks, made with a server secret
   (`PAPER_CACHE_SECRET`); links are rebuilt from ids when a row is read; and nothing from the
   cache decides what may be added. Without the secret there is no cache.
8. **Searching is metered, not charged to Groq.** `paper_search` in `record_usage`: 20 a day signed
   in, 5 for demo sessions, a cached answer still counts. It does not touch the global question
   ceiling. Demo sessions can search but not add.
9. **Fallback, and saying so.** Timeouts are four seconds. If OpenAlex fails or is out of budget,
   arXiv answers and the screen says so; arXiv results have no licence in the search, so they only
   open at the source. If none answers, the screen says that.

## Rejected

- Fetching the link the browser sends: a made-up link is the classic way to make a server fetch
  something it should not.
- A service-role key in the API to write the cache: it would break D22.
- Declaring 20 MiB for every added paper: the counter for the student's storage would be wrong, and
  the size cannot be changed afterwards.

## What would change this

If OpenAlex's terms or arXiv's forbid keeping copies for this use, only decision 3's list changes.
If Semantic Scholar's licence does not cover this site, "Similar papers" is hidden by not setting
its key; nothing else changes.

## Not verified when this was written

OpenAlex's terms of service PDF could not be read; arXiv's OAI `license` element name and values;
Semantic Scholar's single-paper recommendations endpoint and identifier forms; whether OpenAlex's
content-service copy is the `best_oa_location` copy. Each is stated in the report for this slice.

## Addendum, 2026-12-30: "Only papers I can add here"

The dialog has a switch, on at first. On, OpenAlex is asked for `best_oa_location.license` of
cc-by, cc-by-sa or cc0, the same field the parser reads, so a result is only ever dropped, never
promoted. arXiv papers in the answer still wait for arXiv's own record. The switch has its own
cache key. Checked on ten non-arXiv papers: OpenAlex's licence matched the publisher's page ten
times and the content-service PDF matched the `best_oa_location` PDF nine times byte for byte
(the tenth differs only in date stamps). One-click OpenAlex adds therefore stay on.

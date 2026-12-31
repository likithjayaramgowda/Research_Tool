# 30. Find papers: three sources behind one interface, a signed cache, and downloads only from a fixed list

Date: 2026-12-30. Status: proposed (built on branch `feat/find-papers`; nothing is on hosted or
`main`). Slice D44.

## Context

Students want to find papers from inside a topic and add them to their library. The API has no
service-role key (D22), so everything it does for a student is done with that student's own token.
The sources have their own limits, and two of them are for the whole site, not for one student.

## Decisions

1. **One `PaperSource` shape in `litlens_core.papers`, two sources.** OpenAlex is the main search and
   finds similar papers (by meaning, see the 2026-12-31 addendum on Semantic Scholar), arXiv is the
   fallback and the record for arXiv papers. A result has the same fields whichever source gave it, and a missing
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
Semantic Scholar is no longer used (see the last addendum).

## Not verified when this was written

OpenAlex's terms of service PDF could not be read; arXiv's OAI `license` element name and values;
whether OpenAlex's
content-service copy is the `best_oa_location` copy. Each is stated in the report for this slice.

## Addendum, 2026-12-30: "Only papers I can add here"

The dialog has a switch, on at first. On, OpenAlex is asked for `best_oa_location.license` of
cc-by, cc-by-sa or cc0, the same field the parser reads, so a result is only ever dropped, never
promoted. arXiv papers in the answer still wait for arXiv's own record. The switch has its own
cache key. Checked on ten non-arXiv papers: OpenAlex's licence matched the publisher's page ten
times and the content-service PDF matched the `best_oa_location` PDF nine times byte for byte
(the tenth differs only in date stamps). One-click OpenAlex adds therefore stay on.

## Addendum, 2026-12-31: the one-click rule follows the best copy

The first rule refused every paper that has an arXiv id, which refused ACL Anthology papers whose
CC BY copy we would download from OpenAlex's content service. The rule is now the owner's:

* One click when the file we download is OpenAlex's best open copy, that copy is **not hosted on
  arXiv**, and its licence is CC BY, CC BY-SA or CC0. OpenAlex's licence is the licence of that copy,
  and the content service serves that copy (ten papers checked 2026-12-30).
* For a copy hosted on arXiv, and for a copy whose host OpenAlex does not give (a DOI resolver says
  nothing about where the file is), arXiv's own record still decides, one paper at a time.
* The host of the best copy comes from the pdf address, else the landing page, kept as plain host
  text (`Route.copy_host`, `core/papers/hosts.py: clean_host`). Anything under arxiv.org is arXiv.
* `papers.copy_host` records which host served the added copy ("aclanthology.org", "arxiv.org"), and
  `papers.source` is now the source of the **copy** (an OpenAlex result added from arXiv's copy says
  `arxiv`, with arXiv's link), so what was added is on record.
* Rejected: trusting OpenAlex's licence when its best copy is on arXiv (it disagreed with arXiv's own
  record for four of six); using the arXiv record for a paper whose copy is elsewhere (it describes
  the preprint, not the file we hold).

## Addendum, 2026-12-31: Similar papers come from OpenAlex, Semantic Scholar is gone

Semantic Scholar's key form refuses private email addresses, so there is no key. "Similar papers"
now uses OpenAlex, and all Semantic Scholar code, the key setting, the attribution line and the
privacy sentence are removed. The `PaperSource` interface stays.

* **Chosen: OpenAlex's meaning search (`search.semantic`)** on the paper's title and abstract
  (cut to 1,400 characters; the limit without a paid plan is 1,500). **Rejected: the `related_works`
  list** on the paper's record. It costs about a tenth as much ($0.0001, one list call, against
  $0.001) but on 5 demo papers it gave worse neighbours: for Ragas it listed five 2025-26 papers
  about *secure* RAG, none about evaluation, where the meaning search returned RAGChecker, ARES and
  RAGBench. Two of its ten ids also pointed at works the list call did not return.
  Results of both on 5 papers: `docs/find-papers-similar-test.md`.
* **Cost of a click:** the lookup of the paper's own record is a single-entity get, free
  (OpenAlex "Example costs", read 2026-12-31). The meaning search is $0.001, the same as a keyword
  search, and is charged to the student as one `paper_search` like any search. So the $1 daily
  budget is about 1,000 similar-paper clicks, shared with every other search.
* **Lookup order:** the arXiv DOI (`10.48550/arXiv.<id>`) first, then the paper's own DOI. A paper's
  DOI can be a placeholder from a template (Seven Failure Points carries `10.1145/nnnnnnn.nnnnnnn`),
  so the DOI in the PDF is the second choice.
* **Hiding:** a paper OpenAlex does not know (404 on every identifier, or no title) and a spent daily
  budget (402 or 429) both give `similar_unavailable`, with no charge for the first. The page shows
  the message and, when it is closed, no longer offers the button for that paper that visit. A
  source that is down is a different error (`sources_unavailable`, try later) and hides nothing.
  Demo visitors never see the button. The button is **not** hidden before the click for a paper
  OpenAlex does not know: that would need a lookup for every paper in the library on every page
  load, and the gate allows one OpenAlex meaning search a second.
* **Its own line at the door:** OpenAlex allows one meaning search a second, but its other calls
  are allowed many, so the database gate has a source `openalex_semantic` (1 second apart). The
  paper itself is removed from its results by id and by title ignoring case and punctuation, since
  OpenAlex often holds one paper as two records (Ragas came back as itself under another id).
* **Privacy:** OpenAlex receives the paper's DOI or arXiv id, then the title and abstract it holds
  itself for that paper; never the student's words. The privacy page says so.
* **Licence and quota rules:** unchanged. A result is added by the same rule as any search result.

# Find papers: three real searches (2026-12-30)

Made from this machine with the code in `api/app/paper_sources.py`, **without** an OpenAlex key (the
free keyless budget, $0.001 a search) and with the real `http_fetch`. Words are generic on purpose.
"One click" counts what the search itself could mark addable: CC BY, CC BY-SA or CC0 on OpenAlex's
best open location and a way to fetch it. A paper that is also on arXiv is **not** marked at search
time: arXiv's own licence is asked for each one (one every 3 s) before its button shows.

| Search | Source | Results | CC BY on OpenAlex | of those on arXiv (need arXiv's word) | One click now | Time |
|---|---|---|---|---|---|---|
| retrieval augmented generation | OpenAlex | 10 | 7 | 6 | 0 (1 with a key) | 923 ms |
| graph neural networks | OpenAlex | 10 | 1 | 1 | 0 | 744 ms |
| remote work productivity | OpenAlex | 8 | 2 | 0 | 0 without a key, 2 with one | 571 ms |

(The first row's "0 (1 with a key)": the one open result that is not on arXiv has OpenAlex-hosted
content, which needs `OPENALEX_API_KEY`.)

arXiv's own record for ten arXiv papers (nine from the first search, one from the second; OAI-PMH,
3 s apart, 163 to 374 ms each):

| arXiv says | Papers |
|---|---|
| `nonexclusive-distrib` (no copy) | 5 |
| CC BY | 3 |
| CC BY-NC-ND | 1 |
| CC BY-NC-SA | 1 |

Of the six arXiv papers OpenAlex called CC BY, arXiv agrees on two; for the other four it says
non-exclusive (3) or CC BY-NC-SA (1). arXiv also gives CC BY to a third paper that OpenAlex leaves
blank. So OpenAlex's word is wrong for an arXiv copy more often than right here, which is why arXiv's
record decides (ADR 0030, decision 3) and why the button waits for it.

arXiv search (fallback) for the same first words: 10 results in 578 ms. Its answer has no licence, so
none can be added from it.

## 2026-12-30 (evening): with an OpenAlex key, and the "Only papers I can add here" filter

Real calls with a free OpenAlex key. The filter is `best_oa_location.license:cc-by|cc-by-sa|cc0`
(the licence on the copy the content service holds). arXiv papers still wait for arXiv's own
record, one at a time, 3 seconds apart; the last column is what arXiv said for every one of them.

| Search | Filter | Results | One click | Waiting for arXiv | arXiv allowed | Addable | Time |
|---|---|---|---|---|---|---|---|
| retrieval augmented generation | off | 10 | 1 | 6 | not asked | n/a | 965 ms |
| retrieval augmented generation | on | 10 | 1 | 9 | 5 | **6** | 683 ms |
| graph neural networks | off | 10 | 0 | 1 | not asked | n/a | 607 ms |
| graph neural networks | on | 10 | 1 | 9 | 6 | **7** | 718 ms |
| remote work productivity | off | 8 | 2 | 0 | not asked | n/a | 594 ms |
| remote work productivity | on | 10 | 9 | 0 | 0 | **9** | 620 ms |

### Is the licence about the file we download? (10 papers that are not on arXiv)

Spent about $0.12 of the day's OpenAlex budget (ten content downloads at $0.01, a few searches).
For each paper: OpenAlex's licence on `best_oa_location`, the publisher's own page, and a byte
comparison of the content service's PDF with the PDF at `best_oa_location.pdf_url`.

- Licence on the publisher's page agrees with OpenAlex (CC BY 4.0): **10 of 10** (ACL Anthology 2,
  five small open-access journals, a DOI-redirected journal 3). One journal page states it in a footer
  sentence, not as a link.
- Content copy is the `best_oa_location` copy: **9 of 10 byte-for-byte identical**. The tenth is
  the same length and differs in 74 bytes, all inside the PDF's creation and modification dates
  (the publisher regenerated the file). Same text.
- Limits of this: ten papers, mostly small journals and the ACL Anthology, none from the big
  publishers. It shows the two agree for these ten, not that they always do.

## 2026-12-31: the one-click rule follows the best copy, not the preprint

Owner's rule: one click when the file we download is OpenAlex's best open copy, that copy is not
hosted on arXiv, and its licence is CC BY, CC BY-SA or CC0. For a copy hosted on arXiv (or one whose
host OpenAlex does not give), arXiv's own record still decides, asked one paper at a time.

| Search | Filter | Results | One click | Waiting for arXiv | arXiv allows | Addable | Before this rule |
|---|---|---|---|---|---|---|---|
| retrieval augmented generation | on | 10 | 9 | 1 | 1 | **10** | 6 |
| graph neural networks | on | 10 | 4 | 6 | 4 | **8** | 7 |
| remote work productivity | on | 10 | 9 | 0 | 0 | **9** | 9 |

Real adds with the OpenAlex key, into a scratch student's local topic (rows read back, then deleted):

| Paper | Best open copy | Added as | Stored row |
|---|---|---|---|
| Active Retrieval Augmented Generation (arXiv 2305.06983; arXiv's record: non-exclusive) | ACL Anthology | one click, OpenAlex content service | cc-by, source openalex, copy_host aclanthology.org, 702,939 bytes, 2023, 9 authors |
| Corrective Retrieval Augmented Generation (arXiv 2401.15884; arXiv's record: non-exclusive) | ACL Anthology | one click | cc-by, openalex, aclanthology.org, 413,938 bytes, 2026, 4 authors |
| Evaluating Retrieval Quality in RAG (arXiv 2404.13781) | not stated by OpenAlex | arXiv's record said CC BY, so added from arXiv | cc-by, source arxiv, copy_host arxiv.org, link arxiv.org/abs/2404.13781, 750,644 bytes, 2024, 2 authors |

The two ACL papers are the ones the first rule refused. The content-service file for the first is
the same size (702,939 bytes) as in the ten-paper check on 2026-12-30.

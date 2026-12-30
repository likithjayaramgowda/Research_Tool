# Find papers: three real searches (2026-12-30)

Made from this machine with the code in `api/app/paper_sources.py`, **without** an OpenAlex key (the
free keyless budget, $0.001 a search) and with the real `http_fetch`. Words are generic on purpose.
"One click" counts what the search itself could mark addable: CC BY, CC BY-SA or CC0 on OpenAlex's
best open location and a way to fetch it. A paper that is also on arXiv is **not** marked at search
time: arXiv's own licence is asked for each one (one every 3 s) before its button shows.

| Search | Source | Results | CC BY on OpenAlex | of those on arXiv (need arXiv's word) | One click now | Time |
|---|---|---|---|---|---|---|
| retrieval augmented generation | OpenAlex | 10 | 8 | 7 | 0 (1 with a key) | 923 ms |
| graph neural networks | OpenAlex | 10 | 1 | 1 | 0 | 744 ms |
| remote work productivity | OpenAlex | 8 | 2 | 0 | 0 without a key, 2 with one | 571 ms |

(The first row's "0 (1 with a key)": the one open result that is not on arXiv has OpenAlex-hosted
content, which needs `OPENALEX_API_KEY`.)

arXiv's own record for ten of the first search's arXiv papers (OAI-PMH, 3 s apart, 163 to 374 ms
each):

| arXiv says | Papers |
|---|---|
| `nonexclusive-distrib` (no copy) | 5 |
| CC BY | 3 |
| CC BY-NC-ND | 1 |
| CC BY-NC-SA | 1 |

So three of the ten could be added, although OpenAlex called seven of them CC BY.
This is why arXiv's record decides (ADR 0030, decision 3), and why the button waits for it.

arXiv search (fallback) for the same first words: 10 results in 578 ms. Its answer has no licence, so
none can be added from it.

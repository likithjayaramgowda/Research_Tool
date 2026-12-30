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

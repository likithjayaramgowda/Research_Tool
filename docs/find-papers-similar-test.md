# "Similar papers" on OpenAlex: two ways tried on five demo papers (2026-12-31)

Both ways were run for real against OpenAlex with the owner's key (about $0.012 in all; the key is
never printed). The papers are from the three demo topics (RAG evaluation, exoplanets, remote work).
The first five results are shown. **A** is the `related_works` list of the paper's own record
($0.0001 for the list call). **B** is the meaning search on title and abstract ($0.001), which is
what LitLens uses. The lookup of the paper's own record is free in both.

## Ragas (RAG evaluation)
A related_works: Entwicklung eines Systems auf Basis von RAG zur Unterstützung… (2026) · Towards Secure RAG: A Comprehensive Review of Threats (2026) · A Survey of Secure RAG (2026) · A Security Meta-Model for RAG Systems (2026) · SafeRAG: Benchmarking Security in RAG (2025)
B meaning search: RAGChecker (2024) · ARES (2024) · RAGBench (2024) · A Systematic Literature Review of RAG: Techniques, Metrics… (2025) · RAGEval: Scenario Specific RAG Evaluation Dataset Generation (2025)
(Ragas itself came back as "RAGAs" under a second record; it is removed by title.)

## SelfCheckGPT (hallucination detection)
A: FactSelfCheck (2026) · FactAlign (2024) · Consistency Is the Key: Detecting Hallucinations… (2025) · Identifying LLM hallucinations in health communication (2025) · Decomposed Entailment for Factuality Checking (2026)
B: FacTool (2025) · Self-Alignment for Factuality (2024) · Self-Checker: Plug-and-Play Modules for Fact-Checking (2024) · Language Models Hallucinate, but May Excel at Fact Verification (2024) · A New Benchmark and Reverse Validation Method for Passage-level Hallucination Detection (2023)

## A JWST transmission spectrum of a nearby Earth-sized exoplanet (exoplanets)
(OpenAlex holds no abstract for it: B searched on the title alone, 75 characters.)
A: the same planet's other papers and close relatives: Detectable Molecular Features above Hydrocarbon Haze (2019) · Earth as a Transiting Exoplanet (2023) · Characterizing Atmospheres of Transiting Earth-like Exoplanets Orbiting M Dwarfs (2021) · A Transmission Spectrum of the Sub-Earth Planet L98-59 b (2022) (first entry was the same paper, another record)
B: HST transmission spectroscopy of HD 189733b (2011) · Observing transiting planets with JWST: prime targets (2017) · Transmission Spectroscopy of the Habitable Zone Exoplanet LHS 1140 b with JWST/NIRISS (2024) · A benchmark JWST near-infrared spectrum for WASP-39 b (2024) · Awesome SOSS: WASP-96b with NIRISS/SOSS (2023)

## The global polarisation of remote work (remote work)
A: How revolutionary is going remote? (2026) · Changing work/places: Remote work and rural and coastal revival (2026) · The new geography of remote jobs in Europe (2024) · Remote work as a new dimension of polarisation (2023) (one id returned nothing)
B: ICTs and the urban-rural divide (2020) · The new geography of remote jobs in Europe (2024) · The new geography of remote jobs? Evidence from Europe (2023) · The International Price of Remote Work (2021) · Spatialities of remote work across the EU regions (2025)

## Work From Home and Privacy Challenges (remote work)
A: Surveillance and the future of work (2023) · Remote Working Pre- and Post-COVID-19: New Threats and Risks to Security and Privacy (2021) · Working from Home: Privacy Concerns arise during COVID-19 (2021) · Blurred spaces and erosions of privacy (2025) (one id returned nothing)
B: Surveillance and the future of work (2023) · Occupational Health Problems… Novice Working-From-Home Workers (2021) · Work from home in the post-COVID world (2022) · Exploring layers of context-related work-from-home demands during COVID-19 (2022) · Teleworking from home experiences… among public health workers (2022)

## Reading it
* A is cheaper and, for the privacy paper, as good or better (it kept to privacy and security; B
  drifted to working-from-home health and demands). For Ragas it was clearly wrong (security, not
  evaluation) and for the JWST paper it gave the planet's own close neighbours, which B did not.
* B is more even and stays on the topic of the paper's title and abstract; its weak spot is a paper
  with no abstract (the JWST one searched on 75 characters, and returned general transmission papers).
* B returns the paper itself under a second record fairly often; the code removes it by id and title.
* Both give a mix of years; neither knows which papers the student already has (that is marked
  afterwards, as for any search).

LitLens uses B: one call, steady quality, no second round trip. A is a cheap fallback if the daily
budget ever becomes the problem.

## The code path, run for real (2026-12-31)
The same five papers plus Seven Failure Points (whose PDF carries a template DOI, `10.1145/nnnnnnn…`)
were run through the real functions (`similar_candidates`, `lookup_openalex_doi`, `similar_openalex`,
duplicate and self removal): all six found by their arXiv DOI, 9 to 10 results each, none of them the
paper itself.

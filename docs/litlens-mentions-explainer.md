# LitLens: @-mentions in search (slice 2.8, D37)
_Worked out by Harshini on 2026-12-10 in three questions; Likith's hand-written piece. Read before the 2.8 prompt and before an interview._

## The idea in one line
A student can write "@RAGAS how is faithfulness computed?" or "@ARES @RAGChecker how does each judge faithfulness?" and LitLens searches only those papers, giving each one its own share of the passages.

## The three decisions
1. **Filter inside each search, not at the end.** Each search (keyword and meaning) keeps only its best results. If the "only these papers" filter ran on the fused list afterwards, other papers would already have taken most places, and a mentioned paper could end up with one passage or none. Filtering first gives every place to the mentioned papers, and each search scans fewer rows. *Analogy: the 10 tallest students in one school, not the 10 tallest people in the city who happen to be from that school.*
2. **Each mentioned paper gets its own places.** Filtering to two papers and taking the top 10 isn't enough: if one paper uses the question's words more often, it can take all 10, and the comparison never sees the other. So passages are ranked within each paper and the best are kept per paper. With 10 places: one paper gets all 10; two papers get 5 each; three get 3 each; at most 5 papers, 2 each. *Interview line: global top-k lets one source crowd out the others, so comparisons need per-source quotas.*
3. **The early refusal still applies.** @ narrows where LitLens looks; it doesn't make a poor match good. If the best passage is below the minimum similarity, LitLens refuses without calling the AI, exactly as without @. With several papers, a paper with nothing above the minimum is left out and the answer says so ("Nothing relevant found in …").

## Safety
The filter only narrows. Row-level security still decides what the caller can see (`hybrid_search` stays `security invoker`), so mentioning a paper id that isn't yours returns nothing.

## Likith's SQL (commented), for Claude Code to fit into `hybrid_search`
```sql
-- @-mentions (D37), Likith Jayaram Gowda.
-- New optional inputs:
--   only_papers uuid[] default null   -- null = whole collection, as before
--   per_paper   int    default null   -- places per paper when 2+ papers are named
--
-- 1. The filter goes INSIDE both searches, before each picks its top results.
--    Filtering the fused list afterwards would let other papers take the
--    places first, so a mentioned paper could end up with no passages.
--    (Add this line to the WHERE of the keyword search and of the meaning search.)
and (only_papers is null or c.paper_id = any(only_papers))

-- 2. With two or more papers, each paper gets its own places: rank the fused
--    results within each paper and keep the best per_paper from each, so one
--    paper's wording can't crowd out another.
, ranked_in_paper as (
  select f.*,
         row_number() over (partition by f.paper_id order by f.rrf_score desc) as rank_in_paper
  from fused f
)
select *
from ranked_in_paper
where only_papers is null
   or cardinality(only_papers) = 1
   or rank_in_paper <= per_paper
order by rrf_score desc
limit match_count;

-- 3. Security is unchanged: security invoker, so RLS still decides what the
--    caller can see. This filter only narrows the search.
```
Each search's candidate pool is shared by the mentioned papers; if one paper still gets too few candidates in testing, the pool per search grows, not the rule.

## Interview questions
1. Why filter before ranking rather than after?
2. Why isn't "filter to two papers, take the top 10" enough for a comparison?
3. Does @ change the early refusal? Why not?
4. Is the paper filter a security boundary? What is?
5. What can @ still not do? (Questions that need whole papers: "which of my papers use X?" That is paper cards, 3.1, and Gap Check, 3.4.)

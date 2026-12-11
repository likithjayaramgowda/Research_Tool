# Golden set

The questions LitLens is measured against, over the 10 demo papers (D14).

- **Drafted by:** Claude Code (Anthropic's Claude, model claude-sonnet-5-5), 2026-12-10
- **Reviewed by:** Likith Jayaram Gowda , 2026-12-11
- **Signed off:** Likith Jayaram Gowda , 2026-12-11
- **Report half:** A04, A05, A06, A07, A11, A12, A13, A17, A18, A22, A23, A24, A25, A30, A31, A32, A34, A36, A38, A40, U02, U04, U06, U08, U10, U13, U14, U16, U18, U20

**40 answerable** (8 why, 8 how, 9 numbers, 7 what, 8 comparison) and **20 unanswerable** (10 near-misses, 4 off-topic, 6 false premises).

## The two halves

From 2026-12-11 the set is split in two. The **report half** (listed above: 20 answerable, 4 of
each kind, and 10 unanswerable) is what published numbers come from, and **no setting is ever
tuned on it**. The other 30 are the tuning half.

It was picked by a fixed rule, not by how any question scored: sort each group (answerable,
unanswerable) by kind and then id, and take every second one. One limit: the first full run
used all 60, and it is what suggested any-word search and a threshold of 0.84, so those two
choices were not made blind to the report half. Later ones are.

## Revisions before review

Claude Code revised the first draft on 2026-12-11, at Likith's request, before the review and
sign-off recorded above.

- **Reference answers trimmed to what the gold passage says:** A17 (dropped Flan-T5-large and
  GPT-4), A31 (dropped "8 RAG systems"), A32 (dropped "mix relevant and irrelevant claims"),
  A35 (dropped ARES's separate classifier per metric).
- **A27:** the question now says "GPT annotator", as the passage does, not "GPT-4".
- **A10:** checked, unchanged. Its passage follows "In the single-hop setting, generating training
  data is straightforward", so "single-hop" is right.
- **Reworded the way a student would ask:** A07, A09, A12, A22, A29, A32.
- **Replaced two off-topic questions with near-misses:** U12 (was the northern lights) and U13
  (was diesel engines).
- **@-mentions** use the app's new, longer short names for two papers. Same papers.

## How to review

For each question: is it something a student would really ask? Does the gold passage answer
it, and is the one-line answer right? Edit anything in place, or replace a question outright.
Keep the layout (the headings and the `**Question:**`, `**Gold:**` lines), because the
harness reads this file. A gold passage must be copied exactly from the paper; run
`uv run python evals/cli.py check` after editing and it will say which one doesn't match.

When you're done, put your name and the date on **Reviewed by** and **Signed off** above.
Until then the harness refuses to run more than 5 questions.

`@Name` marks a paper picked with an @-mention, written as the app inserts it.
Passages are quoted from CC BY 4.0 papers (`apps/web/src/lib/demo/papers.json`).

## Answerable

### A01 · why

**Question:** Why can't earlier fact-checking approaches be applied easily to a system like ChatGPT?

**Reference answer:** They need either the model's output probabilities, which ChatGPT may not expose, or an external database wired in through complex modules.

**Gold:** selfcheckgpt, p. 1

> Existing fact-checking approaches either require access to the output probability distribution (which may not be available for systems such as ChatGPT) or external databases that are interfaced via separate, often complex, modules.

### A02 · how

**Question:** How does the n-gram variant of SelfCheckGPT approximate the language model's token probabilities?

**Reference answer:** It trains a simple n-gram model on the sampled responses plus the response being assessed.

**Gold:** selfcheckgpt, p. 4

> In practice, due to time and/or cost constraints, there can only be a limited number of samples N. Consequently, we train a simple n-gram model using the samples {S1 , ..., SN } as well as the main response R (which is assessed), where we note that including R can be considered as a smoothing method where the count of each token in R is increased by 1.

### A03 · numbers

**Question:** How well did annotators agree when labelling the sentences in the SelfCheckGPT dataset?

**Reference answer:** Cohen's kappa was 0.595 for three classes (moderate) and 0.748 for two classes (substantial).

**Gold:** selfcheckgpt, pp. 5-6

> The inter-annotator agreement, as measured by Cohen's κ (Cohen, 1960), has κ values of 0.595 and 0.748, indicating moderate and substantial agreement (Viera et al., 2005) for the 3-class and 2-class scenarios, respectively.

### A04 · how

**Question:** How does Ragas estimate whether an answer is relevant to the question?

**Reference answer:** An LLM generates questions from the answer, and their embedding similarity to the original question gives the score.

**Gold:** ragas, pp. 3-4

> To estimate answer relevance, for the given answer as(q), we prompt the LLM to generate n potential questions qi based on as(q), as follows: We then obtain embeddings for all questions using the text-embedding-ada-002 model, available from the OpenAI API. For each qi, we calculate the similarity sim(q, qi) with the original question q, as the cosine between the corresponding embeddings.

### A05 · why

**Question:** Why does Ragas treat it as a problem when the retrieved context contains irrelevant information?

**Reference answer:** Long context costs money to send to an LLM, and LLMs use long passages less well, especially information in the middle.

**Gold:** ragas, pp. 2-3

> This is important given the cost associated with feeding long context passages to LLMs. Moreover, when context passages are too long, LLMs are often less effective in exploiting that context, especially for information that is provided in the middle of the context passage (Liu et al., 2023).

### A06 · numbers

**Question:** How many Wikipedia pages was the WikiEval dataset built from, and how were they chosen?

**Reference answer:** 50 pages about events since the start of 2022, preferring recently edited ones.

**Gold:** ragas, p. 4

> To construct the dataset, we first selected 50 Wikipedia pages covering events that have happened since the start of 2022 5 . In selecting these pages, we prioritised those with recent edits.

### A07 · what

**Question:** If I want to say a model uses search results well, how should it behave when they help and when they have nothing to do with the question?

**Reference answer:** Relevant context should improve its performance, and irrelevant context should not hurt it.

**Gold:** robust, pp. 1-2

> Our definition for retrieval-robust LLMs states that: (a) when relevant, the retrieved context should improve model performance; (b) when irrelevant, the retrieved context should not hurt model performance.

### A08 · numbers

**Question:** When the authors checked errors by hand, how often had retrieval really caused the model to get it wrong?

**Reference answer:** In 73% of the cases (65% to 85% depending on the setting), over 240 annotated examples.

**Gold:** robust, pp. 8-9

> We manually annotated 40 examples in each setting (240 overall), and find that automatic errors indeed correlate with cases in which retrieval augmentation caused the model to err in 73% of the cases (65%-85% in each setting).

### A09 · why

**Question:** What goes wrong if you use an entailment check to weed out unhelpful search results before the model reads them?

**Reference answer:** It is good at spotting irrelevant context but too strict, so it also throws away relevant passages.

**Gold:** robust, pp. 1-2

> Our results show that this natural baseline is highly effective at identifying irrelevant contexts, but is too strict and discards relevant ones as well

### A10 · how

**Question:** How are the training examples with relevant and irrelevant contexts created for single-hop questions?

**Reference answer:** The retriever's top result is used as relevant context; a low-ranked or random passage is used as irrelevant context.

**Gold:** robust, p. 4

> To create training examples with relevant contexts, we return the top-1 context from RC, and for irrelevant contexts, we either return a low-ranked result from RC(q) or a random context (i.e., RC(q′ ) for another question q′ ).

### A11 · how

**Question:** How was the training data for Self-RAG's critic model produced?

**Reference answer:** GPT-4 was prompted to generate reflection tokens, and that knowledge was distilled into an in-house critic.

**Gold:** selfrag, pp. 4-5

> A state-of-the-art LLM like GPT-4 (OpenAI, 2023) can be effectively used to generate such feedback (Liu et al., 2023b). However, depending on such proprietary LMs can raise API costs and diminish reproducibility (Chen et al., 2023). We create supervised data by prompting GPT-4 to generate reflection tokens and then distill their knowledge into an in-house C.

### A12 · why

**Question:** According to the Self-RAG authors, what's the problem with looking up the same number of documents for every question?

**Reference answer:** Retrieving regardless of need or relevance makes the model less versatile and can produce unhelpful responses.

**Gold:** selfrag, p. 1

> However, indiscriminately retrieving and incorporating a fixed number of retrieved passages, regardless of whether retrieval is necessary, or passages are relevant, diminishes LM versatility or can lead to unhelpful response generation.

### A13 · numbers

**Question:** How many questions are in the long-tail PopQA subset used to evaluate Self-RAG?

**Reference answer:** 1,399 queries about rare entities with fewer than 100 monthly Wikipedia page views.

**Gold:** selfrag, pp. 6-7

> For PopQA, we use the long-tail subset, consisting of 1,399 rare entity queries whose monthly Wikipedia page views are less than 100.

### A14 · what

**Question:** What scores does ARES report for a RAG system?

**Reference answer:** Context relevance, answer faithfulness and answer relevance.

**Gold:** ares, pp. 1-2

> Given a corpus of documents and a RAG system, ARES reports three evaluation scores: context relevance (is the retrieved information pertinent to the test question), answer faithfulness (is the response generated by the language model properly grounded in the retrieved context), and answer relevance (is the response also relevant to the question).

### A15 · how

**Question:** How does ARES make its scores more reliable than the raw predictions of its judges?

**Reference answer:** It uses prediction-powered inference, combining a small human-annotated set with judge predictions on many unlabelled examples to get tighter confidence intervals.

**Gold:** ares, p. 4

> ARES uses prediction-powered inference (PPI; Angelopoulos et al. 2023) to predict the system scores. PPI is a recent statistical method that provides tighter confidence intervals on a small set of annotated datapoints (i.e., our validation set) by leveraging predictions on a much larger set of non-annotated datapoints.

### A16 · numbers

**Question:** How much GPU memory did the models used in ARES need?

**Reference answer:** About 32 GB, for DeBERTa-v3-Large and FLAN-T5-XXL.

**Gold:** ares, p. 9

> In ARES, DeBERTa-v3-Large (304M) and FLAN-T5-XXL (11.3B) required GPUs with about 32GB of memory to run, taking several hours for fine-tuning and generation, respectively.

### A17 · what

**Question:** What is the Propositionizer?

**Reference answer:** A text generation model the authors fine-tune to take a passage and write out the list of propositions in it.

**Gold:** densex, pp. 3-4

> To segment the Wikipedia pages into propositions, we finetune a text generation model, which we refer to as the Propositionizer. The Propositionizer takes a passage as input and generates the list of propositions within the passage.

### A18 · numbers

**Question:** By how much did EM@500 improve when propositions were put in the prompt instead of passages?

**Reference answer:** By 4.1, 3.2, 2.7 and 2.8 points for SimCSE, Contriever, DPR and GTR.

**Gold:** densex, p. 7

> Using propositions rather than passages in the prompts, the four dense retrievers-SimCSE, ConRetriever, DPR, and GTR-improve by +4.1, +3.2, +2.7, and +2.8 in the EM@500 score.

### A19 · why

**Question:** Why does retrieving propositions get the right answer into a limited word budget more often?

**Reference answer:** Retrieved propositions are denser in information relevant to the query, so the answer is more likely to be within the top words.

**Gold:** densex, p. 7

> Intuitively, compared to sentences or passages as retrieval units, the advantage of propositions is that the retrieved propositions have a higher density of relevant information to the query. With finergrained retrieval units, the correct answer to the query would more likely appear in the top-l retrieved words by a dense retriever.

### A20 · what

**Question:** In the failure points report, what does it mean when an answer is "not extracted"?

**Reference answer:** The answer was in the context but the model failed to pull it out, typically because of noise or contradicting information.

**Gold:** failures, p. 4

> FP4 Not Extracted Here the answer is present in the context, but the large language model failed to extract out the correct answer. Typically, this occurs when there is too much noise or contradicting information in the context.

### A21 · numbers

**Question:** How large was the BioASQ case study, in documents and questions?

**Reference answer:** 4017 open access documents and 1000 questions.

**Gold:** failures, pp. 3-4

> We downloaded 4017 open access documents from the BioASQ dataset and had a total of 1000 questions.

### A22 · why

**Question:** Why is it so hard to try out a chatbot that answers from your documents before anyone has actually used it?

**Reference answer:** No test data exists for them; it has to be created synthetically or found by piloting the system.

**Gold:** failures, pp. 2-3

> Thus, RAG systems are difficult to test as no data exists and needs to be experimentally discovered through either a) synthetic data generation, or b) piloting the system with minimal testing.

### A23 · how

**Question:** How does the AI Tutor cope with follow-up questions such as "Explain this concept further"?

**Reference answer:** A rewriter uses the previous dialogue to rewrite the query and resolve what is ambiguous.

**Gold:** failures, p. 3

> We implemented a chat interface where previous dialogue between the user and the AI Tutor was used as part of the context for each question. The rewriter considers this context and rewrites the query to resolve ambiguous requests such as 'Explain this concept further. '

### A24 · what

**Question:** What do the EvalGen authors mean by "criteria drift"?

**Reference answer:** People need criteria to grade outputs, but grading outputs changes and sharpens their criteria, so criteria can't be fully fixed beforehand.

**Gold:** evalgen, pp. 1-2

> We observed a "catch-22" situation: to grade outputs, people need to externalize and define their evaluation criteria; however, the process of grading outputs helps them to define that very criteria. We dub this phenomenon criteria drift, and it implies that it is impossible to completely determine evaluation criteria prior to human judging of LLM outputs.

### A25 · numbers

**Question:** How much did coverage improve in the product pipeline when EvalGen was used instead of SPADE?

**Reference answer:** From 49% to 73%, with an assertion set less than half the size.

**Gold:** evalgen, pp. 6-7

> Specifically, in the product pipeline, EvalGen produced an assertion set less than half the size of SPADE's and increased coverage from 49% to 73%.

### A26 · how

**Question:** Once the user stops grading, how does EvalGen decide which assertion to keep for each criterion?

**Reference answer:** It picks the candidate with the highest alignment with the user's grades, optionally within a false failure rate threshold.

**Gold:** evalgen, pp. 5-6

> Once the user does not want to grade LLM outputs anymore, or is finished grading all outputs, for each criterion, we select the candidate assertion with the highest alignment with the user's grades. The user can provide a threshold for the false failure rate (as defined in Section 5) such that EvalGen only selects assertions that do not exceed this threshold.

### A27 · numbers

**Question:** How closely did the GPT annotator used for RAGBench agree with human judgements?

**Reference answer:** 93% at example level and 95% at span level on the DelucionQA test split.

**Gold:** ragbench, pp. 6-7

> We find that our GPT annotator achieves 93% and 95% exampleand span-level agreement with human judgements on the DelucionQA test split (Table 2).

### A28 · what

**Question:** What does the completeness metric in RAGBench capture?

**Reference answer:** How much of the relevant information in the context the response actually uses.

**Gold:** ragbench, pp. 5-6

> Completeness Completeness is another new metrics we introduce to measure how well the response incorporates all the relevant information in the context.

### A29 · why

**Question:** Why is it tougher for a model to tell which retrieved text matters for a question than which text an answer actually used?

**Reference answer:** Most retrieved documents are related to the query, so the model must work out the answer to know which information is actually needed.

**Gold:** ragbench, p. 9

> Utilization can be assessed through a straightforward semantic comparison between the context and the response. In contrast, relevance is a more intricate metric. Due to the nature of RAG, the majority of retrieved documents are semantically related to the query. However, mere semantic similarity is insufficient. The model must ascertain whether the provided context includes specific information necessary to accurately answer the question. Thus, the task inherently involves deriving the correct answer, followed by assessing what information in the context may be used to arrive at that answer.

### A30 · what

**Question:** What does RAGChecker's self-knowledge metric measure?

**Reference answer:** The proportion of correct claims that no retrieved chunk supports, so the generator produced them from its own knowledge.

**Gold:** ragchecker, p. 5

> A correct claim not entailed by any chunk can only be based on generator's self-knowledge, thus the proportion of these claims reflects how many correct claims are generated on its own.

### A31 · how

**Question:** How was the data for RAGChecker's meta evaluation put together for human annotators?

**Reference answer:** As pairs of responses from two baseline RAG systems to the same query, 280 in all, which annotators compare on correctness, completeness and overall assessment.

**Gold:** ragchecker, p. 6

> Each meta evaluation instance is a pair of responses from two baseline RAG systems given the same query. By considering all combinations over 10 domains and 28 baseline pairs, we end up with 280 instances for pairwise human preference labeling. For each instance, annotators compare a pair of responses based on correctness, completeness, and overall assessment.

### A32 · why

**Question:** When RAGChecker checks how much of what the search brought back is useful, why does it count whole pieces of text instead of single facts?

**Reference answer:** Chunk-level precision is easier to interpret, because RAG systems usually work with documents cut into chunks of a fixed size.

**Gold:** ragchecker, p. 5

> Note that a chunk-level precision provides better interpretability than a claim-level one, because in practice RAG systems usually work with documents processed to be text chunks in a fixed size.

### A33 · comparison

**Question:** How do @Ragas and @ARES each judge whether retrieved context is relevant?

**Reference answer:** Ragas has an LLM extract the sentences needed to answer the question and scores from those; ARES fine-tunes a DeBERTa classifier to label the passage relevant or not.

**Gold:** ragas, pp. 3-4

> To estimate context relevance, given a question q and its context c(q), the LLM extracts a subset of sentences, Sext, from c(q) that are crucial to answer q, using the following prompt:

**Gold:** ares, p. 3

> To prepare our RAG evaluation judges, we use our synthetic dataset to fine-tune DeBERTa-v3Large judges (discussed in subsection 4.1) to evaluate three different capabilities

### A34 · comparison

**Question:** What is the unit that gets checked in @SelfCheckGPT compared with @RAGChecker?

**Reference answer:** SelfCheckGPT scores each sentence by its consistency with sampled responses; RAGChecker breaks text into claims and checks whether each is entailed.

**Gold:** selfcheckgpt, pp. 3-4

> We design SelfCheckGPT to predict the hallucination score of the i-th sentence, S(i), such that S(i) ∈ [0.0, 1.0], where S(i) → 0.0 if the i-th sentence is grounded in valid information and S(i) → 1.0 if the i-th sentence is hallucinated.

**Gold:** ragchecker, p. 4

> For this purpose, we introduce two components: 1) a text-to-claim extractor that decomposes a given text T into a set of claims {ci}, and 2) a claim-entailment checker to determine whether a given claim c is entailed (∈) in a reference text Ref or not (/∈).

### A35 · comparison

**Question:** What model does @ARES fine-tune as its judge, and what does @RAGBench fine-tune as its evaluator?

**Reference answer:** Both fine-tune DeBERTa-v3-Large; RAGBench starts from an NLI checkpoint and adds a shallow prediction head for each metric.

**Gold:** ares, p. 3

> To prepare our RAG evaluation judges, we use our synthetic dataset to fine-tune DeBERTa-v3Large judges (discussed in subsection 4.1)

**Gold:** ragbench, p. 8

> We fine-tune a DeBERTa-v3-Large [11] NLI checkpoint 3 from Laurer et al. [18] with one key architecture modification: we add a shallow prediction head for each of the output RAG metrics, which allows us to compute all TRACe metrics in a single forward pass.

### A36 · comparison

**Question:** How much training data do @Self-RAG and @Making Retrieval-Augmented Language Models Robust each use?

**Reference answer:** Self-RAG uses 150k instruction-output pairs; the robustness work limits itself to 1,000 single-hop or 500 multi-hop questions.

**Gold:** selfrag, p. 7

> In total, we use 150k instruction-output pairs.

**Gold:** robust, pp. 4-5

> Since we are mostly interested in the low-data regime, we limit the number of questions in D to 1,000 in the single-hop setting and 500 in the multi-hop setting (splitting multi-hop questions to multiple examples for each step)

### A37 · comparison

**Question:** How do @Ragas and @Who Validates the Validators? differ in how much they rely on human judgements?

**Reference answer:** Ragas aims to evaluate without human ground truth; EvalGen asks people to grade some outputs and uses the grades to choose evaluators.

**Gold:** ragas, p. 1

> With Ragas, we put forward a suite of metrics which can be used to evaluate these different dimensions without having to rely on ground truth human annotations.

**Gold:** evalgen, p. 1

> While generating candidate implementations (Python functions, LLM grader prompts), EvalGen asks humans to grade a subset of LLM outputs; this feedback is used to select implementations that better align with user grades.

### A38 · comparison

**Question:** What do @Dense X Retrieval and @RAGChecker each recommend about the size of retrieved chunks or units?

**Reference answer:** Dense X finds finer units (propositions) beat passages; RAGChecker says moderately more and larger chunks improve recall, and larger fewer chunks give better precision under a limit.

**Gold:** densex, p. 1

> Our experiments reveal that indexing a corpus by fine-grained units such as propositions significantly outperforms passage-level units in retrieval tasks.

**Gold:** ragchecker, p. 9

> While a better embedding model leads to improvements in both precision and recall, moderately increasing the number and size of chunks improves recall and thus F1 with minimal efforts in practice. Note that the effect saturates as the total amount of relevant information is fixed, so they need not be too large for a balanced cost-performance. On the other hand, given a limited number of context, larger chunk sizes with fewer chunks are preferred for better context precision.

### A39 · comparison

**Question:** How big are the benchmarks introduced by @RAGBench and @RAGChecker, and how many domains do they cover?

**Reference answer:** RAGBench has 100k examples in five industry domains; RAGChecker's has 4,162 queries across 10 domains.

**Gold:** ragbench, p. 1

> In response, we introduce RAGBench: the first comprehensive, large-scale RAG benchmark dataset of 100k examples. It covers five unique industry-specific domains and various RAG task types.

**Gold:** ragchecker, p. 6

> For comprehensive evaluations, we curate a benchmark containing 4,162 queries across 10 domains.

### A40 · comparison

**Question:** What do @Seven Failure Points and @Making Retrieval-Augmented Language Models Robust say goes wrong when noisy or irrelevant passages reach the model?

**Reference answer:** The failure points report says the model fails to extract an answer that is there; the robustness paper says irrelevant evidence can distract it and cause cascading errors in multi-hop reasoning.

**Gold:** failures, p. 4

> FP4 Not Extracted Here the answer is present in the context, but the large language model failed to extract out the correct answer. Typically, this occurs when there is too much noise or contradicting information in the context.

**Gold:** robust, p. 1

> This is particularly important in multi-hop reasoning scenarios, where misuse of irrelevant evidence can lead to cascading errors.

## Unanswerable

Each search below ran over **every passage of all 10 papers**, reference lists included
(664 passages), ignoring case. The counts are passages that match, by paper;
the note says what reading them showed. The search covers the parsed text, so anything
printed only inside a figure image would not be found.

### U01 · near-miss

**Question:** How long does Ragas take to score a single answer?

**Why unanswerable:** Ragas describes its metrics and their agreement with people, never how long they take.

**Searched:**

- `latency` → ares 1, evalgen 4, failures 4
- `seconds|runtime|run time` → evalgen 2, failures 5, selfrag 1

**What the matches show:** No Ragas passage matches either. The matches are other papers talking about latency in general.

### U02 · near-miss

**Question:** What inter-annotator agreement did the human annotations used by ARES reach?

**Why unanswerable:** ARES uses human annotations but reports no agreement figure for them.

**Searched:**

- `kappa|κ|inter-?annotator` → selfcheckgpt 2
- `annotators? agree` → ragas 1, selfcheckgpt 1

**What the matches show:** No ARES passage matches. The figures found belong to SelfCheckGPT (kappa) and Ragas (95% and 90%).

### U03 · near-miss

**Question:** How many hours did it take to train Self-RAG's 13B model?

**Why unanswerable:** Self-RAG gives the hardware, epochs and batch size, but no training time.

**Searched:**

- `hours` → ares 1, densex 1, evalgen 2, robust 2
- `A100|training (time|took)` → robust 2, selfrag 1

**What the matches show:** Self-RAG's only relevant match is its hardware (4 Nvidia A100). The training times found belong to the robustness paper (3.5 hours), ARES (several hours) and Dense X (500 GPU hours to split Wikipedia).

### U04 · near-miss

**Question:** How well does proposition retrieval from Dense X Retrieval work on German Wikipedia?

**Why unanswerable:** The study is English only and says so.

**Searched:**

- `German` → ares 1, densex 2, evalgen 1, selfrag 2
- `other languages|multilingual|non-English|English Wikipedia` → ares 2, densex 8, ragbench 1, ragchecker 1, selfrag 1

**What the matches show:** Dense X says it is limited to English Wikipedia and leaves other languages to future work. "German" appears only inside example text about Easter customs and dog breeds.

### U05 · near-miss

**Question:** How many students in the AI Tutor pilot said the tool helped them learn?

**Why unanswerable:** The report says the pilot has 200 students and that findings will come later.

**Searched:**

- `AI Tutor` → failures 5
- `satisfaction|students? (said|reported|found|rated)` → evalgen 1

**What the matches show:** Every AI Tutor passage describes the system or lessons from building it. None reports what students thought.

### U06 · near-miss

**Question:** Which dated GPT-4 model version did EvalGen use to write its candidate assertions?

**Why unanswerable:** EvalGen says GPT-4 without a version.

**Searched:**

- `gpt-4-\d{4}` → ragbench 1
- `GPT-4 (version|snapshot|turbo)` → no passage in any paper

**What the matches show:** The only dated version in any paper is RAGBench's (gpt-4-0125-preview).

### U07 · near-miss

**Question:** What did it cost in API or GPU fees to run RAGChecker over its whole benchmark?

**Why unanswerable:** RAGChecker gives the price of its human annotators, not of running the checker.

**Searched:**

- `dollars?|USD|\$ ?\d` → failures 1, ragas 1, ragchecker 1, selfcheckgpt 1
- `g5\.48xlarge|compuation cost|evaluation cost` → ragchecker 2

**What the matches show:** RAGChecker's money figure is 255 dollars paid to student annotators. It names the AWS machine it used and says it downsampled data to lower cost, without giving a figure.

### U08 · near-miss

**Question:** What temperature setting did Ragas use when calling gpt-3.5-turbo-16k?

**Why unanswerable:** Ragas names the model but no temperature.

**Searched:**

- `temperature` → ragbench 1, ragchecker 1, robust 1, selfcheckgpt 1, selfrag 2

**What the matches show:** No Ragas passage matches. Other papers give their own temperatures.

### U09 · off-topic

**Question:** What is the recommended daily dose of ibuprofen for an adult?

**Why unanswerable:** Nothing in these papers is about medicine doses.

**Searched:**

- `ibuprofen|paracetamol` → no passage in any paper
- `dosage|\bdose\b` → evalgen 1

**What the matches show:** The one match is an EvalGen prompt asking a model to list dosages from call transcripts. No drug or amount is given.

### U10 · off-topic

**Question:** Who won the 2022 FIFA World Cup?

**Why unanswerable:** Not about these papers.

**Searched:**

- `World Cup|FIFA` → selfrag 1

**What the matches show:** The one match is an example answer about Ronaldinho's "FIFA World Player of the Year" awards. No World Cup winner is named.

### U11 · off-topic

**Question:** How do I keep a sourdough starter alive?

**Why unanswerable:** Not about these papers.

**Searched:**

- `sourdough|\byeast\b|\bbread\b` → no passage in any paper

**What the matches show:** No matches.

### U12 · near-miss

**Question:** How much slower is it to search Dense X Retrieval's proposition index than its passage index?

**Why unanswerable:** The paper discusses search time and index size, but reports no timing that compares the two.

**Searched:**

- `search times?|slower|latency` → failures 4, evalgen 4, ares 1, densex 1
- `queries per second|milliseconds|speed[- ]?up|times (as )?(long|slow)` → failures 1, selfrag 1

**What the matches show:** Dense X says there are six times as many propositions as passages, that its index is about 768GB, and that good indexing "can enable sub-linear search times". It gives no measured time for either index. The other matches are about latency in general.

### U13 · near-miss

**Question:** Which vector database does the AI Tutor use to store the course material?

**Why unanswerable:** The paper describes what the AI Tutor indexes but never names its database.

**Searched:**

- `AI ?Tutor` → failures 5
- `vector (database|db|store)` → ragbench 4, failures 2
- `faiss|chroma|pinecone|weaviate|milvus|qdrant|pgvector|elasticsearch|azure (ai|cognitive) search` → ragbench 4, ares 1, densex 1

**What the matches show:** The AI Tutor passages name Whisper for transcribing videos, but no database. The failures paper mentions vector databases only in general. FAISS is named by ARES, Dense X and RAGBench for their own experiments, not for the AI Tutor.

### U14 · off-topic

**Question:** How is capital gains tax worked out when you sell a house?

**Why unanswerable:** Not about these papers.

**Searched:**

- `capital gains|\btax(es)?\b` → no passage in any paper

**What the matches show:** No matches.

### U15 · false-premise

**Question:** Why does Ragas need human-written reference answers to compute faithfulness?

**Why unanswerable:** It doesn't: Ragas is reference-free by design.

**Searched:**

- `reference-free|reference answers` → ragas 5, selfcheckgpt 1

**What the matches show:** Ragas says the opposite: it is "a framework for reference-free evaluation" for settings where reference answers may not be available.

### U16 · false-premise

**Question:** How is the PPO reinforcement learning loop set up to train Self-RAG's generator?

**Why unanswerable:** Self-RAG does not use PPO: critique tokens are added to the training data offline.

**Searched:**

- `\bPPO\b|reinforcement learning` → evalgen 2, selfrag 4

**What the matches show:** Self-RAG contrasts itself with PPO: "we compute critique offline and directly insert them into the training corpus, where the generator LM is trained with a standard LM objective".

### U17 · false-premise

**Question:** Why did the ARES authors find that RAGAS ranks RAG systems more accurately than ARES does?

**Why unanswerable:** They found the opposite.

**Searched:**

- `more accurate(ly)?( ranking)?.{0,40}than RAGAS|than RAGAS` → ares 3, ragchecker 1
- `beating the existing` → ares 1

**What the matches show:** ARES says it "ranked RAG systems more accurately than RAGAS and GPT-3.5 across all the explored datasets".

### U18 · false-premise

**Question:** Why did Dense X Retrieval conclude that whole passages are better retrieval units than propositions?

**Why unanswerable:** It concluded the opposite.

**Searched:**

- `outperforms? (retrieval by )?(sentences or )?passage` → densex 3

**What the matches show:** Dense X says retrieval by propositions outperforms passage-level and sentence-level retrieval.

### U19 · false-premise

**Question:** Which GPT-4 judge did RAGBench find to beat its fine-tuned DeBERTa model?

**Why unanswerable:** None: the fine-tuned DeBERTa did as well as or better than the LLM judges.

**Searched:**

- `DeBERTa.{0,80}(outperforms|competitive)` → ragbench 3
- `outperforms (few-shot )?LLM judges` → ragbench 2

**What the matches show:** RAGBench says the fine-tuned DeBERTa "outperforms few-shot LLM judges across numerous domains" and "performs competitively with billionparameter LLM Judges".

### U20 · false-premise

**Question:** How large was the improvement RAGChecker got by increasing the overlap between chunks?

**Why unanswerable:** There was no real improvement: overlap barely matters.

**Searched:**

- `chunk overlap|overlap ratio` → ragchecker 5

**What the matches show:** RAGChecker has a finding headed "Chunk Overlap Does Not Matter a Lot": it "minimally affects generation performance".

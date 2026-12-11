# Does the judge agree with a person?

**Result of Claude's check (2026-12-11): agrees on 10 of 13 sentences.** All three disagreements
are the judge being too generous. This is a second model's reading, not a person's: the
**Person:** blanks are still open.

For each sentence, read the passages it cites, then write **agree** or **disagree**
(with what you would have said) after the judge's verdict.

---

## A01. Why can't earlier fact-checking approaches be applied easily to a system like ChatGPT?

**1.** Earlier fact‑checking methods often require the model’s token‑level probability distribution, which is not exposed by black‑box systems such as ChatGPT. (cites [1])

Judge: **supported**, supported by [1]. Claude: agree Person:

**2.** They also typically depend on external databases to retrieve evidence, adding complexity and making them hard to use when no database interface is available. (cites [2])

Judge: **partly**, supported by [2]. Claude: agree Person:

Passage [1]

```text
Generative Large Language Models (LLMs) such as GPT-3 are capable of generating highly fluent responses to a wide variety of user prompts. However, LLMs are known to hallucinate facts and make non-factual statements which can undermine trust in their output. Existing fact-checking approaches either require access to the output probability distribution (which may not be available for systems such as ChatGPT) or external databases that are interfaced via separate, often complex, modules. In this work, we propose "SelfCheckGPT", a simple sampling-based approach that can be used to fact-check the responses of black-box models in a zero-resource fashion, i.e. without an external database. SelfCheckGPT leverages the simple idea that if an LLM has knowledge of a given concept, sampled responses are likely to be similar and contain consistent facts. However, for hallucinated facts, stochastically sampled responses are likely to diverge and contradict one another. We investigate this approach by using GPT-3 to generate passages about individuals from the WikiBio dataset, and manually annotate the factuality of the generated passages. We demonstrate that SelfCheckGPT can: i) detect non-factual and factual sentences; and ii) rank passages in terms of factuality. We compare our approach to several baselines and show that our approach has considerably higher AUC-PR scores in sentence-level hallucination detection and higher correlation scores in passage-level factuality assessment compared to grey-box methods. 1
```

Passage [2]

```text
Existing fact-verification approaches follow a multi-stage pipeline of claim detection, evidence retrieval and verdict prediction (Guo et al., 2022; Zhong et al., 2020). Such methods, however, require access to external databases and can have considerable inference costs.
```

---

## A04. How does Ragas estimate whether an answer is relevant to the question?

**1.** Ragas estimates answer relevance by prompting an LLM with a description of “Answer Relevancy” and asking it to rank each answer based on how directly it addresses the question while penalizing redundant or incomplete information. (cites [1])

Judge: **supported**, supported by [1]. Claude: disagree: unsupported. The passage describes the paper's "GPT Ranking" baseline, not how Ragas works, so the answer is wrong. Person:

Passage [1]

```text
For instance, for evaluating answer relevance, we used the following prompt: Answer Relevancy measures the degree to which a response directly addresses and is appropriate for a given question. It penalizes the present of redundant information or incomplete answers given a question. Given an question and answer, rank each answer based on Answer Relevancy. question: [question] answer 1: [answer 1] answer 2: [answer 2] The results in Table 1 show that our proposed metrics are much closer aligned with the human judgements than the predictions from the two baselines. For faithfulness, the Ragas prediction are in general highly accurate. For answer relevance, the agreement is lower, but this is largely due to the fact that the differences between the two candidate answers are often very subtle. We found context relevance to be the hardest quality dimension to evaluate. In particular, we observed that ChatGPT often struggles with the task of selecting the sentences from the context that are crucial, especially for longer contexts.
```

---

## A08. When the authors checked errors by hand, how often had retrieval really caused the model to get it wrong?

**1.** Manual inspection showed that retrieval augmentation was the true cause of errors in about 73 % of the examined cases. (cites [1])

Judge: **supported**, supported by [1]. Claude: agree Person:

Passage [1]

```text
When Does Irrelevant Context Cause Errors? To assess errors caused by irrelevant context, we manually looked at examples from NQ, 2WIKIMQA and STRATEGYQA, where models succeed without retrieval, but fail with it. Specifically, we look at examples where the model is prompted with the SA-RMix prompt that includes both top-1 and low-ranked retrieved result and is presented with low-rank or random retrieved evidence during inference. We manually annotated 40 examples in each setting (240 overall), and find that automatic errors indeed correlate with cases in which retrieval augmentation caused the model to err in 73% of the cases (65%-85% in each setting). We provide additional details and statistical tests in §A.4. We then take a deeper look at the errors. For NQ we find that when using low-ranked context, the wrong generated answer entity appears in the retrieved context in the majority (77%) of the cases, but only in 37% when retrieving random contexts. This suggests that irrelevant context can cause errors even when the generated entities are not retrieved, as shown in §A.4, Fig. 6. For multi-hop questions, we test whether irrelevant context leads to errors in question decomposition, or in answering intermediate questions. We find that when retrieving low-ranked passages, most of the errors (68%) for the explicit 2WIKIMQA are in intermediate answers, contrary to the implicit STRATEGYQA were errors are more prevalent in intermediate questions (77% of the cases, we provide an example in §A.4, Fig. 7). Similarly, when retrieving random contexts, most errors (60%) for 2WIKIMQA are in intermediate questions. This suggests that irrelevant context can cause errors in generating both an answering strategy and the answer itself, depending on the task and the retrieved context. When Do NLI Models Fail?
```

---

## A13. How many questions are in the long-tail PopQA subset used to evaluate Self-RAG?

**1.** The long-tail PopQA subset contains 1,399 questions. (cites [1])

Judge: **supported**, supported by [1]. Claude: agree Person:

Passage [1]

```text
We conduct evaluations of our SELF-RAG and diverse baselines on a range of downstream tasks, holistically evaluating outputs with metrics designed to assess overall correctness, factuality, and fluency. Throughout these experiments, we conduct zero-shot evaluations, where we provide instructions describing tasks without few-shot demonstrations (Wei et al., 2022; Sanh et al., 2022). Details of our experiments' settings, including test-time instructions, are available in the Appendix Section B.1. Closed-set tasks include two datasets, i.e., a fact verification dataset about public health (PubHealth; Zhang et al. 2023) and a multiple-choice reasoning dataset created from scientific exams (ARC- Challenge; Clark et al. 2018). We use accuracy as an evaluation metric and report on the test set. We aggregate the answer probabilities of target classes for both of these datasets (Appendix Section B.2). Short-form generations tasks include two open-domain question answering (QA) datasets, PopQA (Mallen et al., 2023) and TriviaQA-unfiltered (Joshi et al., 2017), where systems need to answer arbitrary questions about factual knowledge. For PopQA, we use the long-tail subset, consisting of 1,399 rare entity queries whose monthly Wikipedia page views are less than 100. As the TriviaQA-unfiltered (open) test set is not publicly available, we follow prior work's validation and test split (Min et al., 2019; Guu et al., 2020), using 11,313 test queries for evaluation. We evaluate performance based on whether gold answers are included in the model generations instead of strictly requiring exact matching, following Mallen et al. (2023); Schick et al. (2023).
```

---

## A17. What is the Propositionizer?

**1.** The Propositionizer is a fine‑tuned Flan‑T5‑Large model that takes a passage as input and generates the list of propositions contained in that passage. (cites [1], [2])

Judge: **supported**, supported by [1, 2]. Claude: agree Person:

Passage [1]

```text
We empirically compare passages, sentences, and propositions as retrieval units on Wikipedia, a commonly-used retrieval source for knowledgeintensive NLP tasks (Petroni et al., 2021). To allow a fair comparison across granularities, we process an English Wikipedia dump from 2021-10-13, as used by Bohnet et al. (2022). We segment each document text into three different granularities: passages, sentences, and propositions. We include the details on passage- and sentence-level segmentation of the corpus in Appendix A. Parsing Passage to Propositions. To segment the Wikipedia pages into propositions, we finetune a text generation model, which we refer to as the Propositionizer. The Propositionizer takes a passage as input and generates the list of propositions within the passage. Following Chen et al. (2023b), we train the Propositionizer with a two-step distillation process. We first prompt GPT-4 (OpenAI, 2023) with an instruction containing the proposition definition and 1-shot demonstration. We include the details of the prompt in Figure 8. We start with a set of 42k passages and use GPT-4 to generate the seed set of paragraph-to-proposition pairs. Next, we use the seed set to finetune a Flan-T5-large model (Chung et al., 2022). We refer to the processed corpus as FACTOIDWIKI. The statistics of FACTOIDWIKI are shown in Table 1. Quality Analysis. We conduct a manual error analysis to understand the quality of propositions generated by GPT-4 and the Propositionizer.
```

Passage [2]

```text
We generated a list of propositions from a given paragraph using GPT-4 with a prompt, as shown in Figure 8. After filtering, 42,857 pairs were used to fine-tune a Flan-T5-Large model. We named the model Propositionizer. The AdamW optimizer was used with a batch size of 64, learning rate of 1e-4, weight decay of 1e-4, and 3 epochs. To compare the proposition generation performance of different models, we set up a development set and an evaluation metric. The development set contains an additional 1,000 pairs collected by GPT-4 using the same approach as the training set. We evaluated the quality of the predicted propositions by the F1 score of two sets of propositions. Motivated by the F1 score of two sets of tokens in BertScore, we designed the F1 score for two sets of propositions. Let P = {p1, ..., pn} denote the set of labeled propositions and ˆ P = {ˆ p1, ..., ˆ pm} the set of predicted propositions. We use sim(pi, ˆ pj) to represent the similarity between two propositions. Theoretically, any text similarity metric can be used. We chose BertScore (Zhang et al., 2020) with roberta-large (Liu et al., 2020) configuration as our sim function since we wanted our metric to reflect the semantic difference between propositions. We define 1 https://spacy.io/ 2 https://huggingface.co/docs/ transformers/en/index Here is a figurative explanation of the F1 score: Recall represents the percentage of propositions in the labeled set that are similar to those in the generated set, Precision represents the percentage of propositions in the generated set that are similar to the labeled set, and F1 is the harmonic mean of Recall and Precision.
```

---

## A23. How does the AI Tutor cope with follow-up questions such as "Explain this concept further"?

**1.** The AI Tutor includes a rewriter that takes the prior dialogue as context and rewrites the user’s query to resolve ambiguous requests such as “Explain this concept further.” (cites [1])

Judge: **supported**, supported by [1]. Claude: agree Person:

Passage [1]

```text
The AI Tutor is a RAG system where students ask questions about the unit and answers are sourced from the learning content. Students are able to verify the answers by accessing a sources list from where the answer came from. The AI Tutor works by integrating into Deakin ' s learning management system, indexing all of the content including PDF documents, videos, and text documents. As part of the Index process, videos are transcribed using the deep learning model Whisper [17] before being chunked. The AI Tutor was developed between August 2023 to November 2023 for a pilot in a unit with 200 students that commenced the 30th of October 2023. Our intention is to present the lessons learned during implementation and present a followup findings at the conclusion of the pilot. This RAG pipeline includes a rewriter to generalise queries. We implemented a chat interface where previous dialogue between the user and the AI Tutor was used as part of the context for each question. The rewriter considers this context and rewrites the query to resolve ambiguous requests such as 'Explain this concept further. '
```

---

## A26. Once the user stops grading, how does EvalGen decide which assertion to keep for each criterion?

**1.** When grading ends, EvalGen selects, for each criterion, the candidate assertion that shows the highest alignment with the user’s grades while respecting any user‑set false‑failure‑rate threshold. (cites [1])

Judge: **supported**, supported by [1]. Claude: agree Person:

Passage [1]

```text
how grades are sampled in the interface. Our system, as depicted in Figure 1b, is structured into three components: Criteria Suggestion. We use an GPT-4 to propose various binary evaluation criteria in natural language, such as response length or tone. Developers can select from these suggestions or add their own criteria. For each criterion, developers can select whether it should be evaluated with a purely code-based function or a function that involves calls to another LLM. Candidate Assertion Synthesis and Execution. Based on the selected criteria, we use GPT-4 to asynchronously generate one or more candidate assertions as code or a grader prompt to be evaluated by an LLM. For each criterion, we issue one call to GPT-4 to generate multiple candidate assertions within markers in a streaming fashion. Every time we detect the end of marker in any GPT-4 response, we parse the candidate assertion and submit it to EvalGen's executor, which will run it on LLM pipeline outputs. Generating multiple candidate assertions improves the probability that there is at least one implementation that aligns with developer expectations. Moreover, for code-based assertions, LLMs occasionally synthesize erroneous functions (e.g., hallucinating a function in a Python library), requiring several candidate assertions. Grading Sampler. This component samples LLM pipeline outputs for the user to give binary feedback on (thumbs up/down). When the user grades an LLM output, we update internal estimates of alignment for each candidate assertion, and we sample the next output for the user to grade. Once the user does not want to grade LLM outputs anymore, or is finished grading all outputs, for each criterion, we select the candidate assertion with the highest alignment with the user's grades. The user can provide a threshold for the false failure rate (as defined in Section 5) such that EvalGen only selects assertions that do not exceed this threshold.
```

---

## A32. When RAGChecker checks how much of what the search brought back is useful, why does it count whole pieces of text instead of single facts?

**1.** RAGCHECKER’s retrieval metrics are defined around whole retrieved chunks rather than individual facts, measuring recall of ground‑truth claims and precision of the retrieved context as chunk‑level units. (cites [1], [2])

Judge: **partly**, supported by [1, 2]. Claude: agree Person:

Passage [1]

```text
Figure 1: Illustration of the proposed metrics in RAGCHECKER . The upper Venn diagram depicts the comparison between a model response and the ground truth answer, showing possible correct( ), incorrect( ), and missing claims( ). The retrieved chunks are classified into two categories based on the type of claims they contain. Below, we define the overall, retriever, and generator metrics, illustrating how each component of the RAG system is evaluated for its performance.
```

Passage [2]

```text
While RAGCHECKER provides a comprehensive evaluation framework for RAG systems, it has a few limitations that should be acknowledged and addressed in future research. First, the diagnostic metrics for the retriever component are less insightful compared to those for the generator. The retrieval metrics primarily focus on the recall of ground truth claims and precision of retrieved context, but they may not fully capture the nuances and complexities of the retrieval process. Developing more sophisticated metrics that consider factors such as the information density, diversity and coherence of the retrieved context could provide deeper insights into the retriever's performance. Second, the metrics proposed in RAGCHECKER do not differentiate between Neutral and Contradiction checking results from RefChecker when evaluating the generated responses. These two types of results may have different impacts on the final response quality, and treating them equally could lead to an incomplete assessment. Future work should explore ways to incorporate the distinction between neutral and contradiction results into the evaluation metrics, potentially assigning different weights or penalties based on their severity. Finally, the evaluation benchmark used in this study is curated based on existing text-only datasets and is limited to English queries and corpus. While this allows for a focused evaluation of RAG systems, it may not fully represent the diverse range of tasks and languages that RAG systems can be applied to. Expanding the benchmark to include datasets from different modalities (e.g., images, audio) and languages would provide a more comprehensive assessment of RAG systems' capabilities and generalization. Additionally, creating benchmark datasets specifically designed for evaluating RAG systems, rather than repurposing existing ones, could help to better capture the unique challenges and requirements of this task. By refining the diagnostic metrics, incorporating the impact of different checking results, and expanding the evaluation benchmark, researchers can gain an even more comprehensive understanding of RAG systems' performance and identify targeted areas for improvement.
```

---

## A36. How much training data do Self-RAG and Making Retrieval-Augmented Language Models Robust each use?

**1.** Self‑RAG is trained on up to 150 k instances, with experiments also using 5 k, 10 k, 20 k and 50 k subsets. (cites [1])

Judge: **supported**, supported by [1]. Claude: agree Person:

Passage [1]

```text
Our framework lets practitioners choose and customize models' behaviors at test time by adjusting such parameters without requiring additional training. Efficiency and accuracy trade-off. Using our framework, practitioners can adjust how often retrieval occurs using the token probability of reward tokens. We evaluate how this adaptive threshold affects overall accuracy and frequency of retrieval, and we evaluate the performance with varying numbers of threshold δ (larger δ results in less retrieval) on PubHealth and PopQA. Figure 3c shows that the model's retrieval frequencies dramatically change on both datasets. as δ varies. On one hand, performance deterioration by retrieving less is smaller on PubHealth but larger in PopQA. Effects of training data size. We conduct an analysis of how the data scale affects the model's performance. In particular, we randomly sample 5k, 10k, 20k, and 50k instances from our original 150k training instances, and fine-tune four SELF-RAG 7B variants on those subsets. Then, we compare the model performance on PopQA, PubHealth, and ASQA (citation precision) with our final SELFRAG trained on the full 150k instances. We also evaluate Figures 4a, 4b and 4c shows the models' performance trained on different amount of data. Across all datasets, increasing data size often shows upward trajectories and the improvements are significantly larger in PopQA and ASQA, while we do not observed such significant improvements on Llama2-FT7B when increasing the training data from 50k to 150k. These results also indicate that further expanding the training data of SELF-RAG may lead to further improvements, although in this work we limit our training data size to 150k. Human evaluations. We conduct small human evaluations on SELF-RAG outputs, as well as the reliability of predicted reflection tokens. In particular, we sampled 50 samples from PopQA and Bio results. Following Menick et al.
```

---

## A40. What do Seven Failure Points and Making Retrieval-Augmented Language Models Robust say goes wrong when noisy or irrelevant passages reach the model?

**1.** Irrelevant or noisy passages cause models to copy answers from the retrieved text, hallucinate incorrect answers or decompositions, and fail to extract the correct answer from the context. (cites [1])

Judge: **partly**, supported by [1]. Claude: agree Person:

**2.** They also lead to “wrong format” responses where the model ignores required output structures, and to “incorrect specificity” where answers are too vague or overly detailed for the user’s need. (cites [2])

Judge: **partly**, supported by [2]. Claude: disagree: unsupported. The passage lists these failure points but never says noisy passages cause them. Person:

**3.** Additionally, noisy context can produce “incomplete” answers that miss information present in the retrieved documents. (cites [2])

Judge: **partly**, supported by [2]. Claude: disagree: unsupported. FP7 does not blame incomplete answers on noisy context. Person:

Passage [1]

```text
a strong retriever (top-1 Google search) incorporating the retrieved context actually hurts model performance on two of the benchmarks (STRATEGYQA and FERMI). Moreover, adding randomly-retrieved contexts dramatically decreases accuracy on all five datasets. Our analysis (§5) shows that irrelevant context causes a wide range of errors, which include copying irrelevant answers from the retrieved sentences and hallucinating incorrect answers and decompositions. Our results demonstrate that finetuning LLMs to be retrieval-robust enables them to ignore irrelevant context while improving their overall accuracy (§4). When using a strong retriever at test time, our finetuned models outperform both models that were finetuned without retrieval, as well as untrained models prompted using in-context learning. To test robustness to noisy context, we evaluate QA accuracy when models are given randomly-retrieved contexts. In this setting, our finetuned models perform on par with those that were finetuned without retrieval, demonstrating retrieval robustness. In addition, our ablation study shows that training models on a mixture of relevant and irrelevant contexts results in models that are much more robust to irrelevant context. To summarize, our main contributions are: We conduct a thorough analysis on the robustness of RALMs to irrelevant retrieved contexts. We show that small NLI models can be used to identify irrelevant context and improve robustness, without updating the model parameters. We demonstrate that training LLMs when to use retrieval helps make models robust to irrelevant context and improve their overall performance, including in challenging multi-hop tasks. 1 1 Our code, data, and models are available at https://github.com/oriyor/ret-robust.
```

Passage [2]

```text
From the case studies we identified a set of failure points presented below. The following section addresses the research question What are the failure points that occur when engineering a RAG system? FP1 Missing Content The first fail case is when asking a question that cannot be answered from the available documents. In the happy case the RAG system will respond with something like "Sorry, I don 't know" . However, for questions that are related to the content but don 't have answers the system could be fooled into giving a response. FP2 Missed the Top Ranked Documents The answer to the question is in the document but did not rank highly enough to be returned to the user. In theory, all documents are ranked and used in the next steps. However, in practice the top K documents are returned where K is a value selected based on performance. FP3 Not in Context - Consolidation strategy Limitations Documents with the answer were retrieved from the database but did not make it into the context for generating an answer. This occurs when many documents are returned from the database and a consolidation process takes place to retrieve the answer. FP4 Not Extracted Here the answer is present in the context, but the large language model failed to extract out the correct answer. Typically, this occurs when there is too much noise or contradicting information in the context. FP5 Wrong Format The question involved extracting information in a certain format such as a table or list and the large language model ignored the instruction. FP6 Incorrect Specificity The answer is returned in the response but is not specific enough or is too specific to address the user ' s need. This occurs when the RAG system designers have a desired outcome for a given question such as teachers for students. In this case, specific educational content should be provided with answers not just the answer. Incorrect specificity also occurs when users are not sure how to ask a question and are too general. 6 https://github.com/openai/evals FP7 Incomplete Incomplete answers are not incorrect but miss some of the information even though that information was in the context and available for extraction. An example question such as "What are the key points covered in documents A, B and C? A better approach is to ask these questions separately.
```

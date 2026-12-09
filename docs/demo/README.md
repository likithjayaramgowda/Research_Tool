# docs/demo: the prepared demo answers

* `questions.json`: the questions asked.
* `drafts.json`: the answers the model gave, with the passages each one cites.
* `review-sheet.md`: every sentence beside its passages, read by a person before publishing.

How they are made and published: [deploy.md](../deploy.md) section 9 and
[ADR 0022](../adr/0022-the-demo-library.md).

## Licences of the quoted text

The repository's MIT licence does **not** cover the passages quoted in `drafts.json` and
`review-sheet.md`. They come from the papers below, each shared by its authors under
[Creative Commons Attribution 4.0 (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)
(licence checked on each arXiv page, 2026-12-08). Changes made: the text was extracted from the
PDF and split into passages, so layout, figures and some formulas are lost or altered. The
answer sentences were written by a language model; the papers' authors have not reviewed or
endorsed them.

* Potsawee Manakul, Adian Liusie, Mark J. F. Gales. "SelfCheckGPT: Zero-Resource Black-Box Hallucination Detection for Generative Large Language Models". arXiv [2303.08896v3](https://arxiv.org/abs/2303.08896v3). CC BY 4.0.
* Shahul Es, Jithin James, Luis Espinosa-Anke, Steven Schockaert. "Ragas: Automated Evaluation of Retrieval Augmented Generation". arXiv [2309.15217v2](https://arxiv.org/abs/2309.15217v2). CC BY 4.0.
* Ori Yoran, Tomer Wolfson, Ori Ram, Jonathan Berant. "Making Retrieval-Augmented Language Models Robust to Irrelevant Context". arXiv [2310.01558v2](https://arxiv.org/abs/2310.01558v2). CC BY 4.0.
* Akari Asai, Zeqiu Wu, Yizhong Wang, Avirup Sil, Hannaneh Hajishirzi. "Self-RAG: Learning to Retrieve, Generate, and Critique through Self-Reflection". arXiv [2310.11511v1](https://arxiv.org/abs/2310.11511v1). CC BY 4.0.
* Jon Saad-Falcon, Omar Khattab, Christopher Potts, Matei Zaharia. "ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems". arXiv [2311.09476v2](https://arxiv.org/abs/2311.09476v2). CC BY 4.0.
* Tong Chen, Hongwei Wang, Sihao Chen, Wenhao Yu, Kaixin Ma, Xinran Zhao, Hongming Zhang, Dong Yu. "Dense X Retrieval: What Retrieval Granularity Should We Use?". arXiv [2312.06648v3](https://arxiv.org/abs/2312.06648v3). CC BY 4.0.
* Scott Barnett, Stefanus Kurniawan, Srikanth Thudumu, Zach Brannelly, Mohamed Abdelrazek. "Seven Failure Points When Engineering a Retrieval Augmented Generation System". arXiv [2401.05856v1](https://arxiv.org/abs/2401.05856v1). CC BY 4.0.
* Shreya Shankar, J. D. Zamfirescu-Pereira, Björn Hartmann, Aditya G. Parameswaran, Ian Arawjo. "Who Validates the Validators? Aligning LLM-Assisted Evaluation of LLM Outputs with Human Preferences". arXiv [2404.12272v1](https://arxiv.org/abs/2404.12272v1). CC BY 4.0.
* Robert Friel, Masha Belyi, Atindriyo Sanyal. "RAGBench: Explainable Benchmark for Retrieval-Augmented Generation Systems". arXiv [2407.11005v2](https://arxiv.org/abs/2407.11005v2). CC BY 4.0.
* Dongyu Ru, Lin Qiu, Xiangkun Hu, Tianhang Zhang, Peng Shi, Shuaichen Chang, Cheng Jiayang, Cunxiang Wang, Shichao Sun, Huanyu Li, Zizhao Zhang, Binjie Wang, Jiarong Jiang, Tong He, Zhiguo Wang, Pengfei Liu, Yue Zhang, Zheng Zhang. "RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation". arXiv [2408.08067v2](https://arxiv.org/abs/2408.08067v2). CC BY 4.0.

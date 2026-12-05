# References

Pathyderm draws on several lines of research and existing systems. This page catalogs the intellectual debts honestly. None of these projects endorse Pathyderm, and any errors of interpretation are ours.

## Path-based GraphRAG

- **PathRAG: Pruning Graph-based Retrieval Augmented Generation with Relational Paths** — Chen, B., Guo, Z., Yang, Z., Chen, Y., Chen, J., Liu, Z., Shi, C., & Yang, C. (2025). [arXiv:2502.14902](https://arxiv.org/abs/2502.14902). Beijing University of Posts and Telecommunications. Upstream code: [BUPT-GAMMA/PathRAG](https://github.com/BUPT-GAMMA/PathRAG).

  Pathyderm's core idea — following explicit paths through a knowledge graph instead of relying on vector similarity — is inspired by this paper. Pathyderm is an independent implementation in Python and is **not affiliated** with the paper's authors.

- **GraphRAG: From Local to Global** — Edge, D., Trinh, H., Cheng, N., Bradley, J., Chao, A., Mody, A., Truitt, S., Larson, J. (Microsoft, 2024). [arXiv:2404.16130](https://arxiv.org/abs/2404.16130).

  Hierarchical community summaries and the global vs local retrieval distinction. Pathyderm's `retrieval.global_search` and `retrieval.local_search` modules echo this split.

- **LightRAG: Simple and Fast Retrieval-Augmented Generation** — Guo, Z., Xia, L., Yu, Y., Ao, T., Huang, C. (BUPT, 2024). [arXiv:2410.05779](https://arxiv.org/abs/2410.05779).

  Dual-level (low/high) keyword extraction. Pathyderm's keyword extractor (`retrieval.keyword_extractor`) follows the same pattern, with a different prompt and scoring model.

## Multi-hop QA evaluation

- **HotpotQA: A Dataset for Diverse, Explainable Multi-hop Question Answering** — Yang, Z., et al. (2018). [arXiv:1809.09600](https://arxiv.org/abs/1809.09600).
- **MuSiQue: Multi-hop Questions via Single-hop Question Composition** — Trivedi, H., Balasubramanian, N., Khot, T., Sabharwal, A. (2022). [arXiv:2108.00573](https://arxiv.org/abs/2108.00573).
- **2WikiMultiHopQA** — Ho, X., Duong Nguyen, A.-K., Sugawara, S., Aizawa, A. (2020). [aclanthology.org/2020.coling-main.580](https://aclanthology.org/2020.coling-main.580/).

These are the public benchmarks Pathyderm targets for reproducible evaluation. See `benchmarks/` for run configurations.

## Agent runtime

- **ReAct: Synergizing Reasoning and Acting in Language Models** — Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., Cao, Y. (2022). [arXiv:2210.03629](https://arxiv.org/abs/2210.03629).
- **Toolformer: Language Models Can Teach Themselves to Use Tools** — Schick, T., et al. (Meta, 2023). [arXiv:2302.04761](https://arxiv.org/abs/2302.04761).

Pathyderm's agent loop (`agents/agent_engine.py`, `agents/runner.py`) follows the ReAct pattern with a tool registry and bounded iterations.

## Citation grounding

- **Self-Refine: Iterative Refinement with Self-Feedback** — Madaan, A., et al. (2023). [arXiv:2303.17651](https://arxiv.org/abs/2303.17651).

Pathyderm's `generation/citefix_pipeline.py` does post-hoc citation correction inspired by this iterative pattern.

## Implementation references

These are projects we read and learned from while building. Some patterns and naming conventions echo theirs:

- [LightRAG (BUPT-GAMMA)](https://github.com/HKUDS/LightRAG) — graph-based RAG, MIT.
- [GraphRAG (Microsoft)](https://github.com/microsoft/graphrag) — production-grade hierarchical GraphRAG, MIT.
- [Verba (Weaviate)](https://github.com/weaviate/Verba) — open-source RAG with a usable UI, BSD-3.
- [Neo4j GraphRAG Python](https://github.com/neo4j/neo4j-graphrag-python) — official Neo4j toolkit, Apache-2.0.
- [Anthropic Cookbook](https://github.com/anthropics/anthropic-cookbook) — agent patterns and tool design.

If you spot a missed reference or feel attribution should be more explicit, please open an issue.

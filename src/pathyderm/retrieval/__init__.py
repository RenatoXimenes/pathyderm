"""
Pathyderm — retrieval
======================

Retrieval layer. Flat structure (without subfolders until real volume).

Components (each in your .py):
- vector_search:   pgvector retrieval
- graph_search:    PathRAG local + global
- lexical_search:  BM25 dual (keywords + query)
- rerank:          local reranker + cross-encoder + LLM judge
- fusion:          RRF (Reciprocal Rank Fusion)
- scorer:          unified scoring
- keyword_extractor: extracts keywords via dispatcher (PR 10 — first call site
                     migrated to new dispatcher)
- pipeline: orchestra fonts in parallel

`pathrag.core.engine.query.*` migration happens in PR 8.
"""

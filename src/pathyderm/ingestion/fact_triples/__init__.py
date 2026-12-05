"""
[Architecture 2] Fact-Triple retrieval layer — SOTA factoid precision.

Extracts and indexes three atomic triples (subject, predicate, object) during ingestion,
allowing direct retrieval in query-time. Thought for factual domains
(legal, medical, administrative) where weak LLMs need to find values
exact in structured documents.

Trade-off:
    + Facoid precision: ~40-60% → ~85-95% with Qwen 0.75B
    + time query: ~30s → ~2s in pure factoids
    + LLM calls query-time: 4-8 → 1 in factoids
    - cost intake: +30-50% tokens (one extra LLM call per chunk)
    - storage: +15-20% (indexing triples)

Opt-in at 2 levels (folder > user default, folder none inheriting user):
    1. user_settings.advanced_config["fact_triples_enabled"] (default: False)
    2. folders.fact_triples_enabled (None=inherit, True/False=override)

Public API:
    resolve_fact_triples_enabled(user_settings, folder) -> bool
    extract_fact_triples(chunk_text, llm_func) -> list[tuple]
    index_fact_triples(triples, namespace, source_id, doc_id, embedding_func)
    search_fact_triples(query, namespace, embedding_func, top_k) -> list[dict]
"""

from .extractor import extract_fact_triples
from .settings import resolve_fact_triples_enabled
from .storage import (
    delete_fact_triples_by_doc_ids,
    delete_fact_triples_by_namespace,
    delete_fact_triples_by_source_ids,
    index_fact_triples,
    search_fact_triples,
)

__all__ = [
    "delete_fact_triples_by_doc_ids",
    "delete_fact_triples_by_namespace",
    "delete_fact_triples_by_source_ids",
    "extract_fact_triples",
    "index_fact_triples",
    "resolve_fact_triples_enabled",
    "search_fact_triples",
]

"""
Hub-aware Graph Retrieval (Semana 3, fix P3).

Principle: Hub entities (with many linked Chunks) tend to dominate
the expansion by entity in the PathRAG, generating contexts diluted by
generic chunks. SOTA 2026 solution:

1. Penalty saturated by number of parent_docs in which the entity appears
   (does not grow without limit — `1/√(1+N)` instead of pure multiplicative IDF).

2. APPLIED CONDITIONLY: Only when entity similarity wants is
   low. When the Query explicitly mentions the hub (e.g., "what the
   Acme debt?"), the hub is the answer — not punishing.

3. Dynamic chunk cap per source entity: limits how much each
   entity may contribute to the final pool.

4. MMR ENTITY-ONTY (not parent_doc): multi-hop intra-doc needs to
   SAMEMO parent chunks (case Edzel: doc-2629 c0+c2)
   duplicate entity DOES NOT affect this; penalize parent_doc kills bridge.

Inspirado em CatRAG (arXiv:2602.01965, Fev/2026):
- Symbolic Anchoring + Query-Aware Dynamic Edge Weighting
- Reduces superhub mass from 47.7% to 42.5% without losing recall

Restrictions:
- No domain regex
- No hardcoded lists of "known hub entities"
- Graph statistics (parent_doc_count, query_similarity)
"""

from __future__ import annotations

import math
from typing import Any


def saturated_hub_penalty(parent_doc_count: int, alpha: float = 1.0) -> float:
    """
    Saturating penalty: 1/√(1+N).
    - 1 doc: 0.707
    - 5 docs: 0.408
    - 20 docs: 0.218
    - 100 docs: 0.0995
    The penalty decays with the inverse square root of the document count.
    """
    pdc = max(0, int(parent_doc_count or 0))
    return alpha / math.sqrt(1.0 + pdc)


def entity_query_similarity(entity_name: str, entity_description: str, query: str) -> float:
    """
    Heuristic cheap similarity entity↔query based on token overlap.
    Do not call LLM/embedding (we already have this upstream via entities_vdb).
    This is fallback when we don't have a retrieval score.
    """
    if not query or not entity_name:
        return 0.0
    q_tokens = {t.lower() for t in query.split() if len(t) >= 3}
    e_tokens = {t.lower() for t in entity_name.split() if len(t) >= 3}
    if entity_description:
        e_tokens |= {t.lower() for t in entity_description.split() if len(t) >= 3}
    if not q_tokens or not e_tokens:
        return 0.0
    overlap = q_tokens & e_tokens
    return len(overlap) / max(len(q_tokens), 1)


def adaptive_entity_score(
    base_score: float,
    entity_name: str,
    entity_description: str,
    query: str,
    parent_doc_count: int,
    sim_threshold: float = 0.30,
    alpha: float = 1.0,
    explicit_query_similarity: float | None = None,
) -> float:
    """
    End of entity score:
    - If query similarity ≥ threshold → maintains base_score (entity is
      explicitly relevant to the query, possibly the answer).
    - Se < threshold → aplica penalty saturada por hubness.
    """
    qs = (
        explicit_query_similarity
        if explicit_query_similarity is not None
        else entity_query_similarity(entity_name, entity_description, query)
    )
    if qs >= sim_threshold:
        return base_score
    penalty = saturated_hub_penalty(parent_doc_count, alpha=alpha)
    return base_score * penalty


def cap_chunks_per_entity(
    entity_chunk_lists: list[list[str]],
    max_per_entity: int,
) -> list[list[str]]:
    """
    Limits how many chunks each source entity can contribute.
    Keep original order (comes from the graph top-K).

    Useful when hub-entity has 97 chunks linked.
    """
    if max_per_entity <= 0:
        return entity_chunk_lists
    return [chunks[:max_per_entity] for chunks in entity_chunk_lists]


def mmr_entity_only(
    candidates: list[dict],
    query_embedding: Any | None,
    embedding_key: str = "__content_embedding",
    entity_source_key: str = "_entity_source",
    score_key: str = "_saliency_score",
    fallback_score_key: str = "score",
    lambda_: float = 0.7,
    same_entity_penalty: float = 0.20,
    k: int | None = None,
) -> list[dict]:
    """
    MMR (Maximal Margin Relevance) penalizing redundancy of
    source entity, NO of parent_doc.

    Multi-hop intra-doc needs Chunks from the same parent_doc.
    Penalizing parent_doc destroys bridge evidence.
    Penalizing entity-source only reduces over-representation of hubs.

    If query_embedding is not available, use existing scores to sort
    + entity-source penalty como tiebreaker.
    """
    if not candidates:
        return candidates

    target_k = k if k is not None else len(candidates)
    selected: list[dict] = []
    pool = list(candidates)

    def _score(c: dict) -> float:
        s = c.get(score_key)
        if s is None:
            s = c.get(fallback_score_key, 0.0)
        try:
            return float(s or 0.0)
        except Exception:
            return 0.0

    while pool and len(selected) < target_k:
        best_idx = -1
        best_score = float("-inf")
        for i, c in enumerate(pool):
            relevance = _score(c)
            if not selected:
                final = relevance
            else:
                # Penalty proportional to the number selected with the same entity
                src = c.get(entity_source_key)
                same_entity_count = sum(
                    1
                    for s in selected
                    if s.get(entity_source_key) and s.get(entity_source_key) == src
                )
                redundancy = same_entity_count * same_entity_penalty
                final = lambda_ * relevance - (1 - lambda_) * redundancy
            if final > best_score:
                best_score = final
                best_idx = i
        if best_idx < 0:
            break
        selected.append(pool.pop(best_idx))

    return selected


__all__ = [
    "adaptive_entity_score",
    "cap_chunks_per_entity",
    "entity_query_similarity",
    "mmr_entity_only",
    "saturated_hub_penalty",
]

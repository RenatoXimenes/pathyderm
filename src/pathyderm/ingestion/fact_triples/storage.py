"""
Insert + search of fact-triples in Postgres (pgvector).

Follows the same pattern as chunk_embeddings / node_embeddings (embedding: vector
without fixed dim, model_name: text to disambiguate between models).

Functions:
    index_fact_triples(triples, namespace, source_id, doc_id, embedding_func)
    search_fact_triples(query, namespace, embedding_func, top_k=5, min_score=0.45)
"""

import json
import logging
import re
import unicodedata
from typing import Any

import numpy as np
from sqlalchemy import text

from pathyderm.db.session import get_engine

logger = logging.getLogger("PathRAG")


def _normalize_subject(subject: str) -> str:
    """Standardizes subject for quick lookup (lowercase + NFKD + remove accents)."""
    if not subject:
        return ""
    nfkd = unicodedata.normalize("NFKD", subject)
    stripped = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", stripped.lower()).strip()


def _embed_payload(subject: str, predicate: str, obj: str) -> str:
    """Text that feeds the embedding.

    We use subject + predicate + object — object also enters because it can
    contain the "response" (e.g. "Jacinto plate 01689-6" beats best with
    the query "what is Jacinto's license plate" than only "Jacinto plates").
    """
    return f"{subject} {predicate} {obj}".strip()


async def index_fact_triples(
    triples: list[tuple[str, str, str]],
    namespace: str,
    source_id: str,
    doc_id: str | None,
    embedding_func: Any,
    confidence: float = 1.0,
    meta: dict | None = None,
) -> int:
    """Inserts triples embedded in Postgres. Returns inserted count."""
    if not triples:
        return 0

    payloads = [_embed_payload(s, p, o) for s, p, o in triples]
    try:
        embeddings = await embedding_func(payloads)
    except Exception as e:
        logger.warning(f"[FactTriples] embedding failed: {e}")
        return 0

    embeddings = np.asarray(embeddings, dtype=np.float32)
    if embeddings.ndim != 2 or len(embeddings) != len(triples):
        logger.warning("[FactTriples] embedding shape mismatch")
        return 0

    model_name = getattr(embedding_func, "model_name", "") or ""
    # Serialize metadata for the explicit JSONB cast in the SQL statement.
    meta_str = json.dumps(meta or {}, ensure_ascii=False)

    rows = []
    for (s, p, o), emb in zip(triples, embeddings, strict=False):
        emb_str = "[" + ",".join(f"{x:.6f}" for x in emb.tolist()) + "]"
        rows.append(
            {
                "namespace": namespace,
                "subject": s,
                "subject_norm": _normalize_subject(s),
                "predicate": p,
                "object": o,
                "source_id": source_id,
                "doc_id": doc_id,
                "confidence": confidence,
                "meta": meta_str,
                "model_name": model_name,
                "embedding": emb_str,
            }
        )

    with get_engine().begin() as conn:
        conn.execute(
            text("""
                INSERT INTO rag_fact_triples
                    (namespace, subject, subject_norm, predicate, object,
                     source_id, doc_id, confidence, meta, model_name, embedding)
                VALUES
                    (:namespace, :subject, :subject_norm, :predicate, :object,
                     :source_id, :doc_id, :confidence, CAST(:meta AS jsonb), :model_name,
                     CAST(:embedding AS vector))
            """),
            rows,
        )

    logger.info(f"[FactTriples] indexed {len(rows)} triples for {namespace}/{source_id}")
    return len(rows)


async def search_fact_triples(
    query: str,
    namespace: str,
    embedding_func: Any,
    top_k: int = 5,
    min_score: float = 0.45,
) -> list[dict]:
    """Triple search by vector similarity + fast-path by subject_norm.

    Two combined layers:
    1. FAST-PATH: if the query contains a "possible name" (token capitalised ≥3
       chars), makes direct lookup by subject_norm. Hits count as score=1.0.
    2. VECTOR: top-K by cosine similarity.

    Dedup by (subject, predicate, object). Return list[dict] with:
        { subject, predicate, object, source_id, doc_id, score, match_type }
    """
    if not query or not query.strip():
        return []

    model_name = getattr(embedding_func, "model_name", "") or ""

    # “Layer 1: fast-path by subject_norm” -
    possible_names = re.findall(r"\b[A-ZÀ-Ý][\wÀ-ÿ]{2,}\b", query)
    fast_results: list[dict] = []

    if possible_names:
        norms = [_normalize_subject(n) for n in possible_names]
        with get_engine().connect() as conn:
            for norm in norms:
                r = conn.execute(
                    text("""
                        SELECT id, subject, predicate, object, source_id, doc_id, confidence
                        FROM rag_fact_triples
                        WHERE namespace = :ns
                          AND subject_norm LIKE :pattern
                        LIMIT 10
                    """),
                    {"ns": namespace, "pattern": f"%{norm}%"},
                ).fetchall()
                for row in r:
                    fast_results.append(
                        {
                            "subject": row[1],
                            "predicate": row[2],
                            "object": row[3],
                            "source_id": row[4],
                            "doc_id": row[5],
                            "score": float(row[6] or 1.0),
                            "match_type": "exact_subject",
                        }
                    )

    # ── Layer 2: vector similarity ──
    vector_results: list[dict] = []
    try:
        q_emb = await embedding_func([query])
        q_emb = np.asarray(q_emb, dtype=np.float32)
        if q_emb.ndim == 2:
            q_vec = q_emb[0]
        else:
            q_vec = q_emb
        q_str = "[" + ",".join(f"{x:.6f}" for x in q_vec.tolist()) + "]"

        with get_engine().connect() as conn:
            r = conn.execute(
                text("""
                    SELECT subject, predicate, object, source_id, doc_id, confidence,
                           1 - (embedding <=> CAST(:q AS vector)) AS score
                    FROM rag_fact_triples
                    WHERE namespace = :ns
                      AND embedding IS NOT NULL
                      AND (model_name = :model OR :model = '' OR model_name IS NULL)
                    ORDER BY embedding <=> CAST(:q AS vector)
                    LIMIT :k
                """),
                {"ns": namespace, "q": q_str, "model": model_name, "k": top_k * 2},
            ).fetchall()
            for row in r:
                score = float(row[6] or 0)
                if score >= min_score:
                    vector_results.append(
                        {
                            "subject": row[0],
                            "predicate": row[1],
                            "object": row[2],
                            "source_id": row[3],
                            "doc_id": row[4],
                            "score": round(score, 3),
                            "match_type": "vector",
                        }
                    )
    except Exception as e:
        logger.warning(f"[FactTriples] vector search failed: {e}")

    # Merge + dedup by (subject, predicate, object)
    seen: set[tuple[str, str, str]] = set()
    merged: list[dict] = []
    for r in fast_results + vector_results:
        key = (r["subject"], r["predicate"], r["object"])
        if key in seen:
            continue
        seen.add(key)
        merged.append(r)

    # Sort by score and cut top_k
    merged.sort(key=lambda x: x["score"], reverse=True)
    return merged[:top_k]


async def delete_fact_triples_by_doc_ids(namespace: str, doc_ids: list[str]) -> int:
    """Removes specific doc_ids-linked triples within a namespace.

    Called on all document delete paths (`adelete_document_*`)
    to also cover legacy banks without shell constraint.
    Returns total of deleted lines.
    """
    if not doc_ids or not namespace:
        return 0
    with get_engine().begin() as conn:
        result = conn.execute(
            text("DELETE FROM rag_fact_triples WHERE namespace = :ns AND doc_id = ANY(:ids)"),
            {"ns": namespace, "ids": list(doc_ids)},
        )
        count = result.rowcount or 0
    if count:
        logger.info(f"[FactTriples] deleted {count} triples for {namespace}/doc_ids={len(doc_ids)}")
    return count


async def delete_fact_triples_by_namespace(namespace: str) -> int:
    """Remove ALL triples from a namespace. Used in delete folder.

    Returns total of deleted lines.
    """
    if not namespace:
        return 0
    with get_engine().begin() as conn:
        result = conn.execute(
            text("DELETE FROM rag_fact_triples WHERE namespace = :ns"),
            {"ns": namespace},
        )
        count = result.rowcount or 0
    if count:
        logger.info(f"[FactTriples] dropped {count} triples for namespace={namespace}")
    return count


async def delete_fact_triples_by_source_ids(namespace: str, source_ids: list[str]) -> int:
    """Removes triples linked to specific chunk_ids (source_id).

    Useful when individual chunks are deleted (e.g. partial re-ingestion).
    """
    if not source_ids or not namespace:
        return 0
    with get_engine().begin() as conn:
        result = conn.execute(
            text("DELETE FROM rag_fact_triples WHERE namespace = :ns AND source_id = ANY(:ids)"),
            {"ns": namespace, "ids": list(source_ids)},
        )
        count = result.rowcount or 0
    if count:
        logger.info(
            f"[FactTriples] deleted {count} triples for {namespace}/source_ids={len(source_ids)}"
        )
    return count

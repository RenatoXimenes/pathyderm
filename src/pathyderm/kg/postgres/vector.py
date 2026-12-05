import json
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, ClassVar

from sqlalchemy import delete, exc, text
from sqlalchemy.engine import Engine

from pathyderm.db.session import SessionLocal, get_engine
from pathyderm.lib.base import BaseVectorStorage
from pathyderm.lib.utils import logger

from .models import (
    ChunkEmbedding,
    EdgeEmbedding,
    NodeEmbedding,
)
from .utils import run_in_executor

# Module-level embedding cache: avoids redundant API calls within the same request.
# Key = query text, Value = (embedding, timestamp)
# TTL = 30s (plenty for a single request cycle)
_embedding_cache: dict[str, tuple[Any, float]] = {}
_EMBEDDING_CACHE_TTL = 30.0
# Hard size cap protects against storms of unique Queries within the TTL window.
_EMBEDDING_CACHE_MAX = 1024


@lru_cache(maxsize=1)
def _supports_halfvec(engine: Engine) -> bool:
    with engine.connect() as connection:
        version = connection.scalar(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        )
    return bool(version) and tuple(map(int, version.split(".")[:2])) >= (0, 7)


@dataclass
class PostgresVectorDBStorage(BaseVectorStorage):
    storage_type: str = "chunks"  # "chunks", "nodes", "edges"

    def __post_init__(self):
        self.engine = get_engine()
        self.Session = SessionLocal

    # Dimension map for known embedding models
    KNOWN_MODELS: ClassVar[dict] = {
        "text-embedding-ada-002": 1536,
        "text-embedding-3-small": 1536,
        "text-embedding-3-large": 3072,
        "text-embedding-004": 768,
        "embedding-001": 768,
        "sentence-transformers/all-MiniLM-L6-v2": 384,
        "Qwen/Qwen3-Embedding-4B": 1024,  # Matryoshka MRL truncation (native 2560 → 1024)
        "Qwen/Qwen3-Embedding-8B": 4096,
        "jina-embeddings-v2-base-en": 768,
        "jina-embeddings-v2-base-pt": 768,
        "jina-embeddings-v3": 1024,
    }
    HNSW_MAX_DIMS = 2000

    # Models that use halfvec HNSW indexes for efficiency (even if dim ≤ HNSW_MAX_DIMS)
    FORCE_HALFVEC: ClassVar[set[str]] = {"Qwen/Qwen3-Embedding-4B"}

    # Instruction-aware embedding models: at query time, prepend task instruction
    # for ~1-5% retrieval precision gain (per Qwen3 docs). No prefix at ingest time.
    INSTRUCTION_AWARE_MODELS: ClassVar[set[str]] = {
        "Qwen/Qwen3-Embedding-0.6B",
        "Qwen/Qwen3-Embedding-4B",
        "Qwen/Qwen3-Embedding-8B",
    }
    # English instruction as recommended by Qwen for multilingual contexts
    RETRIEVAL_INSTRUCTION = (
        "Given a user question, retrieve relevant document passages that contain the answer"
    )

    def _get_model_name(self) -> str:
        """Get the model name from embedding_func. Raises if not set."""
        model_name = getattr(self.embedding_func, "model_name", None)
        if not model_name or model_name == "unknown":
            raise ValueError(
                "embedding_func has no model_name set. "
                "Configure an embedding model in Settings before using vector storage."
            )
        return model_name

    def _get_embedding_sql(self, col: str, param: str) -> tuple[str, str]:
        """
        Builds the SQL expression for vector similarity.
        Uses halfvec casting when the model has a halfvec HNSW index.
        Falls back to raw vector ops when halfvec is not available.

        IMPORTANT: For named params (e.g., ":embedding"), we CANNOT use PostgreSQL's
        `::halfvec(dim)` cast operator because SQLAlchemy's text() parser interprets
        `:halfvec` as a second bind parameter. Instead, we use explicit CAST() syntax
        which is unambiguous for both SQLAlchemy and PostgreSQL.
        """
        model_name = getattr(self.embedding_func, "model_name", None)
        dim = getattr(self.embedding_func, "embedding_dim", None)

        known_dim = self.KNOWN_MODELS.get(model_name, 0)
        prefers_halfvec = model_name in self.FORCE_HALFVEC or known_dim > self.HNSW_MAX_DIMS
        use_halfvec = dim and prefers_halfvec and _supports_halfvec(self.engine)

        if dim:
            hv = f"halfvec({dim})" if use_halfvec else f"vector({dim})"
            # Column uses :: cast (safe — no SQLAlchemy conflict)
            col_expr = f"CAST({col} AS {hv})"
            # Param uses CAST() to avoid :: conflict with SQLAlchemy named params
            param_expr = f"CAST({param} AS {hv})"
            score_expr = f"1 - ({col_expr} <=> {param_expr})"
            order_expr = f"{col_expr} <=> {param_expr}"
        else:
            score_expr = f"1 - ({col} <=> {param})"
            order_expr = f"{col} <=> {param}"

        return score_expr, order_expr

    async def upsert(self, data: dict[str, dict]):
        def _sync_upsert():
            logger.info(f"Inserting {len(data)} vectors to {self.namespace}")
            if not data:
                return []
            contents = [v["content"] for v in data.values()]
            return contents

        if not data:
            return []

        # 1. Get contents — use pure content for embedding.
        # Filename + section_path are available in the goal for the reranker
        # (via build_rerank_context on span_classifier.py), which is cross-encoder
        # and benefits from the methadata without polluting the embedding space.
        # Run 483 (folder 54) regressed -15pp when using _embedding_content here:
        # filename as prefix moved embedding to "filename space"
        # and anonymous Chunks (without prefix) dominated the retrieval.
        contents = [v["content"] for v in data.values()]

        # 2. Embed (async)
        embeddings = await self.embedding_func(contents)

        # 3. Insert (sync)
        def _sync_insert(embeddings_list):
            # Try to get model_name from the first item's metadata if available
            first_item_meta = next(iter(data.values())) if data else {}
            model_name = first_item_meta.get("embedding_model") or self._get_model_name()

            node_params = []
            chunk_params = []
            edge_params = []

            for i, (key, value) in enumerate(data.items()):
                meta = {k: v for k, v in value.items() if k in self.meta_fields}
                meta_to_store = {
                    k: v
                    for k, v in meta.items()
                    if k
                    not in [
                        "content",
                        "full_doc_id",
                        "chunk_order_index",
                        "char_index",
                        "topics",
                    ]
                }

                embedding = embeddings_list[i]
                emb_vector = embedding.tolist() if hasattr(embedding, "tolist") else embedding

                node_id = meta_to_store.get("entity_name")
                src_id = value.get("src_id")
                tgt_id = value.get("tgt_id")
                doc_id = value.get("full_doc_id") or value.get("doc_id")

                if node_id:
                    node_params.append(
                        {
                            "namespace": self.namespace,
                            "node_id": node_id,
                            "embedding": emb_vector,
                            "meta": json.dumps(meta_to_store),
                            "model_name": model_name,
                        }
                    )
                elif src_id and tgt_id:
                    relation_type = (value.get("type") or "related").upper()
                    edge_params.append(
                        {
                            "namespace": self.namespace,
                            "source_id": src_id,
                            "target_id": tgt_id,
                            "relation_type": relation_type,
                            "embedding": emb_vector,
                            "meta": json.dumps(meta_to_store),
                            "model_name": model_name,
                        }
                    )
                elif doc_id and value.get("chunk_order_index") is not None:
                    chunk_ids_raw = value.get("chunk_ids")
                    chunk_ids_list = chunk_ids_raw if chunk_ids_raw is not None else []
                    if not chunk_ids_list and value.get("source_chunk_id"):
                        chunk_ids_list = [value.get("source_chunk_id")]
                    chunk_ids_list = [str(c) for c in chunk_ids_list if c is not None]

                    page_num = value.get("page_number")
                    if isinstance(page_num, list) and len(page_num) > 0:
                        page_num = page_num[0]
                    elif isinstance(page_num, list):
                        page_num = None

                    chunk_params.append(
                        {
                            "namespace": self.namespace,
                            "doc_id": doc_id,
                            "chunk_index": value.get("chunk_order_index"),
                            "chunk_id": key,
                            "embedding": emb_vector,
                            "page_number": int(page_num) if page_num is not None else None,
                            "chunk_ids": chunk_ids_list,
                            "meta": json.dumps(meta_to_store),
                            "model_name": model_name,
                        }
                    )
                else:
                    logger.warning(
                        f"Skipping vector insertion for {key}: neither node, edge, nor chunk identified."
                    )

            with self.Session() as session:
                if node_params:
                    stmt = text("""
                        INSERT INTO node_embeddings (namespace, node_id, embedding, meta, model_name)
                        VALUES (:namespace, :node_id, :embedding, CAST(:meta AS JSONB), :model_name)
                        ON CONFLICT (namespace, node_id, model_name) DO UPDATE SET
                        embedding = :embedding,
                        meta = CAST(:meta AS JSONB),
                        model_name = :model_name
                    """)
                    try:
                        with session.begin_nested():
                            session.execute(stmt, node_params)
                    except exc.IntegrityError:
                        logger.warning(
                            "IntegrityError in bulk node_embeddings insert. Retrying individually. "
                            "(Likely caused by deterministic deduplication race condition)"
                        )
                        for param in node_params:
                            try:
                                with session.begin_nested():
                                    session.execute(stmt, [param])
                            except exc.IntegrityError:
                                logger.warning(
                                    f"Ignored FK violation for node_id='{param['node_id']}'"
                                )
                            except Exception as ie:
                                logger.warning(
                                    f"Failed to insert node embedding '{param['node_id']}': {ie}"
                                )

                if edge_params:
                    stmt = text("""
                        INSERT INTO edge_embeddings (namespace, source_id, target_id, relation_type, embedding, meta, model_name)
                        VALUES (:namespace, :source_id, :target_id, :relation_type, :embedding, CAST(:meta AS JSONB), :model_name)
                        ON CONFLICT (namespace, source_id, target_id, relation_type, model_name) DO UPDATE SET
                        embedding = :embedding,
                        meta = CAST(:meta AS JSONB)
                    """)
                    try:
                        with session.begin_nested():
                            session.execute(stmt, edge_params)
                    except exc.IntegrityError:
                        logger.warning(
                            "IntegrityError in bulk edge_embeddings insert. Retrying individually."
                        )
                        for param in edge_params:
                            try:
                                with session.begin_nested():
                                    session.execute(stmt, [param])
                            except exc.IntegrityError:
                                logger.warning(
                                    f"Ignored FK violation for edge '{param['source_id']}' -> '{param['target_id']}'"
                                )
                            except Exception as ie:
                                logger.warning(f"Failed to insert edge embedding: {ie}")

                if chunk_params:
                    stmt = text("""
                        INSERT INTO chunk_embeddings (namespace, doc_id, chunk_index, chunk_id, embedding, page_number, chunk_ids, meta, model_name)
                        VALUES (:namespace, :doc_id, :chunk_index, :chunk_id, :embedding, :page_number, :chunk_ids, CAST(:meta AS JSONB), :model_name)
                        ON CONFLICT (namespace, doc_id, chunk_index, model_name) DO UPDATE SET
                        chunk_id = :chunk_id,
                        embedding = :embedding,
                        page_number = :page_number,
                        chunk_ids = :chunk_ids,
                        meta = CAST(:meta AS JSONB)
                    """)
                    try:
                        with session.begin_nested():
                            session.execute(stmt, chunk_params)
                    except exc.IntegrityError:
                        logger.warning(
                            "IntegrityError in bulk chunk_embeddings insert. Retrying individually."
                        )
                        for param in chunk_params:
                            try:
                                with session.begin_nested():
                                    session.execute(stmt, [param])
                            except exc.IntegrityError:
                                logger.warning(
                                    f"Ignored FK violation for chunk '{param['chunk_id']}'"
                                )
                            except Exception as ie:
                                logger.warning(f"Failed to insert chunk embedding: {ie}")

                session.commit()
            return []

        return await run_in_executor(_sync_insert, embeddings)

    async def get_vectors(self, keys: list[str]) -> dict[str, list[float]]:
        """Fetch raw embedding vectors by node_id keys."""
        if not keys:
            return {}
        try:
            model_name = self._get_model_name()
        except ValueError:
            return {}

        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_clause = "namespace LIKE :namespace"
                ns_val = self.namespace[:-1] + "%"
            else:
                ns_clause = "namespace = :namespace"
                ns_val = self.namespace

            stmt = text(f"""
                SELECT node_id, embedding::text
                FROM node_embeddings
                WHERE {ns_clause}
                AND model_name = :model_name
                AND node_id = ANY(:keys)
            """)
            result = session.execute(
                stmt,
                {
                    "namespace": ns_val,
                    "model_name": model_name,
                    "keys": keys,
                },
            ).fetchall()

            vectors = {}
            for row in result:
                try:
                    vec = json.loads(row[1])
                    vectors[row[0]] = vec
                except (json.JSONDecodeError, TypeError):
                    pass
            return vectors

    async def check_existing_keys(self, keys: list[str]) -> set[str]:
        """Check which node_ids already have embeddings (lightweight, no vector transfer)."""
        if not keys:
            return set()
        try:
            model_name = self._get_model_name()
        except ValueError:
            return set()

        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_clause = "namespace LIKE :namespace"
                ns_val = self.namespace[:-1] + "%"
            else:
                ns_clause = "namespace = :namespace"
                ns_val = self.namespace

            stmt = text(f"""
                SELECT node_id
                FROM node_embeddings
                WHERE {ns_clause}
                AND model_name = :model_name
                AND node_id = ANY(:keys)
            """)
            result = session.execute(
                stmt,
                {
                    "namespace": ns_val,
                    "model_name": model_name,
                    "keys": keys,
                },
            ).fetchall()

            return {row[0] for row in result}

    async def query_by_node_id(
        self,
        node_id: str,
        top_k: int = 5,
        min_score: float = 0.0,
    ) -> list[dict]:
        """Query similar nodes using the embedding already stored in the DB for a given node_id.
        Avoids transferring the embedding vector via Python — runs entirely in SQL."""
        try:
            model_name = self._get_model_name()
        except ValueError:
            return []

        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_clause = "namespace LIKE :namespace"
                ns_val = self.namespace[:-1] + "%"
            else:
                ns_clause = "namespace = :namespace"
                ns_val = self.namespace

            stmt = text(f"""
                WITH source AS (
                    SELECT embedding
                    FROM node_embeddings
                    WHERE {ns_clause}
                    AND model_name = :model_name
                    AND node_id = :source_node_id
                    LIMIT 1
                )
                SELECT ne.node_id, ne.meta,
                       1 - (ne.embedding <=> source.embedding) as score
                FROM node_embeddings ne, source
                WHERE ne.{ns_clause}
                AND ne.model_name = :model_name
                AND ne.node_id != :source_node_id
                AND vector_dims(ne.embedding) = vector_dims(source.embedding)
                AND 1 - (ne.embedding <=> source.embedding) >= :min_score
                ORDER BY ne.embedding <=> source.embedding
                LIMIT :top_k
            """)
            result = session.execute(
                stmt,
                {
                    "namespace": ns_val,
                    "model_name": model_name,
                    "source_node_id": node_id,
                    "min_score": min_score,
                    "top_k": top_k,
                },
            ).fetchall()

            return [{"entity_name": row[0], "meta": row[1], "score": row[2]} for row in result]

    async def find_similar_pairs(
        self,
        node_ids: list[str],
        min_score: float = 0.9,
        top_per_node: int = 5,
    ) -> list[dict]:
        """
        Single-query batch similarity: finds all pairs among node_ids
        with cosine similarity >= min_score using a SQL self-join.
        Returns [{node_a, node_b, score, meta_a, meta_b}, ...].
        """
        if not node_ids or len(node_ids) < 2:
            return []
        try:
            model_name = self._get_model_name()
        except ValueError:
            return []

        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_clause_a = "a.namespace LIKE :namespace"
                ns_clause_b = "b.namespace LIKE :namespace"
                ns_val = self.namespace[:-1] + "%"
            else:
                ns_clause_a = "a.namespace = :namespace"
                ns_clause_b = "b.namespace = :namespace"
                ns_val = self.namespace

            stmt = text(f"""
                WITH ranked AS (
                    SELECT
                        a.node_id AS node_a,
                        b.node_id AS node_b,
                        1 - (a.embedding <=> b.embedding) AS score,
                        a.meta AS meta_a,
                        b.meta AS meta_b,
                        ROW_NUMBER() OVER (
                            PARTITION BY a.node_id
                            ORDER BY a.embedding <=> b.embedding
                        ) AS rn
                    FROM node_embeddings a
                    JOIN node_embeddings b
                        ON a.namespace = b.namespace
                        AND a.model_name = b.model_name
                        AND a.node_id < b.node_id
                    WHERE {ns_clause_a}
                    AND {ns_clause_b}
                    AND a.model_name = :model_name
                    AND a.node_id = ANY(:node_ids)
                    AND b.node_id = ANY(:node_ids)
                    AND vector_dims(a.embedding) = vector_dims(b.embedding)
                    AND 1 - (a.embedding <=> b.embedding) >= :min_score
                )
                SELECT node_a, node_b, score, meta_a, meta_b
                FROM ranked
                WHERE rn <= :top_per_node
                ORDER BY score DESC
            """)

            result = session.execute(
                stmt,
                {
                    "namespace": ns_val,
                    "model_name": model_name,
                    "node_ids": node_ids,
                    "min_score": min_score,
                    "top_per_node": top_per_node,
                },
            ).fetchall()

            return [
                {
                    "node_a": row[0],
                    "node_b": row[1],
                    "score": float(row[2]),
                    "meta_a": row[3] or {},
                    "meta_b": row[4] or {},
                }
                for row in result
            ]

    async def query_similar_with_filter(
        self,
        embedding: list[float],
        filter_meta: dict,
        top_k: int = 5,
        min_score: float = 0.0,
    ):
        with self.Session() as session:
            if self.storage_type == "nodes":
                table = "node_embeddings"
                select_cols = "node_id, meta"

                if self.namespace.endswith("_*"):
                    user_prefix = self.namespace[:-1] + "%"  # user_X_%
                    where_clauses = ["namespace LIKE :namespace"]
                    params = {
                        "namespace": user_prefix,
                        "embedding": str(embedding),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }
                else:
                    where_clauses = ["namespace = :namespace"]
                    params = {
                        "namespace": self.namespace,
                        "embedding": str(embedding),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }

                where_clauses.append("model_name = :model_name")
                where_clauses.append(f"vector_dims(embedding) = {len(embedding)}")

                for k, v in filter_meta.items():
                    where_clauses.append(f"meta->>'{k}' = :{k}")
                    params[k] = v

                where_sql = " AND ".join(where_clauses)

                stmt = text(f"""
                    SELECT {select_cols}, 1 - (embedding <=> :embedding) as score
                    FROM {table}
                    WHERE {where_sql}
                    AND 1 - (embedding <=> :embedding) >= :min_score
                    ORDER BY embedding <=> :embedding
                    LIMIT :top_k
                """)
                params["min_score"] = min_score

                result = session.execute(stmt, params).fetchall()

                return [{"entity_name": row[0], "meta": row[1], "score": row[2]} for row in result]
            elif self.storage_type == "edges":
                if self.namespace.endswith("_*"):
                    user_prefix = self.namespace[:-1] + "%"  # user_X_%
                    where_clauses = ["namespace LIKE :namespace"]
                    params = {
                        "namespace": user_prefix,
                        "embedding": str(embedding),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }
                else:
                    where_clauses = ["namespace = :namespace"]
                    params = {
                        "namespace": self.namespace,
                        "embedding": str(embedding),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }

                where_clauses.append("model_name = :model_name")
                where_clauses.append(f"vector_dims(embedding) = {len(embedding)}")

                for k, v in filter_meta.items():
                    where_clauses.append(f"meta->>'{k}' = :{k}")
                    params[k] = v

                where_sql = " AND ".join(where_clauses)

                stmt = text(f"""
                    SELECT source_id, target_id, meta, 1 - (embedding <=> :embedding) as score
                    FROM edge_embeddings
                    WHERE {where_sql}
                    AND 1 - (embedding <=> :embedding) >= :min_score
                    ORDER BY embedding <=> :embedding
                    LIMIT :top_k
                """)
                params["min_score"] = min_score

                result = session.execute(stmt, params).fetchall()

                return [
                    {
                        "src_id": row[0],
                        "tgt_id": row[1],
                        "meta": row[2],
                        "score": row[3],
                    }
                    for row in result
                ]
            else:
                if self.namespace.endswith("_*"):
                    user_prefix = self.namespace[:-1] + "%"  # user_X_%
                    where_clauses = ["ce.namespace LIKE :namespace"]
                    params = {
                        "namespace": user_prefix,
                        "embedding": str(embedding),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }
                else:
                    where_clauses = ["ce.namespace = :namespace"]
                    params = {
                        "namespace": self.namespace,
                        "embedding": str(embedding),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }

                where_clauses.append("ce.model_name = :model_name")
                where_clauses.append(f"vector_dims(ce.embedding) = {len(embedding)}")

                for k, v in filter_meta.items():
                    where_clauses.append(f"ce.meta->>'{k}' = :{k}")
                    params[k] = v

                where_sql = " AND ".join(where_clauses)

                stmt = text(f"""
                    SELECT ce.doc_id, ce.chunk_index, rd.content, rd.meta, 1 - (ce.embedding <=> :embedding) as score
                    FROM chunk_embeddings ce
                    JOIN rag_documents rd ON ce.chunk_id = rd.id AND ce.namespace = rd.namespace
                    WHERE {where_sql}
                    AND 1 - (ce.embedding <=> :embedding) >= :min_score
                    ORDER BY ce.embedding <=> :embedding
                    LIMIT :top_k
                """)
                params["min_score"] = min_score

                result = session.execute(stmt, params).fetchall()

                return [
                    {
                        "id": f"{row[0]}_{row[1]}",
                        "content": row[2],
                        "meta": row[3],
                        "score": row[4],
                    }
                    for row in result
                ]

    async def delete(self, ids: list[str]):
        with self.Session() as session:
            session.execute(
                delete(NodeEmbedding).where(
                    NodeEmbedding.namespace == self.namespace,
                    NodeEmbedding.node_id.in_(ids),
                )
            )
            session.commit()

    async def delete_by_doc_id(self, doc_id: str):
        with self.Session() as session:
            # Layer 1: Direct deletion by doc_id (chunks have it in PK)
            session.execute(
                delete(ChunkEmbedding).where(
                    ChunkEmbedding.namespace == self.namespace,
                    ChunkEmbedding.doc_id == doc_id,
                )
            )

            # Layer 2: Meta-based deletion (original approach)
            session.execute(
                delete(NodeEmbedding).where(
                    NodeEmbedding.namespace == self.namespace,
                    text("meta->>'doc_id' = :doc_id OR meta->>'full_doc_id' = :doc_id"),
                ),
                {"doc_id": doc_id},
            )
            session.execute(
                delete(EdgeEmbedding).where(
                    EdgeEmbedding.namespace == self.namespace,
                    text("meta->>'doc_id' = :doc_id OR meta->>'full_doc_id' = :doc_id"),
                ),
                {"doc_id": doc_id},
            )

            # Layer 3: Evidence-table fallback (catches orphans from crashes/partial ingestion)
            # Delete node embeddings linked to this doc via evidence table
            session.execute(
                text("""
                    DELETE FROM node_embeddings ne
                    WHERE ne.namespace = :namespace
                    AND NOT EXISTS (
                        SELECT 1 FROM graph_node_evidence gne
                        WHERE gne.namespace = ne.namespace AND gne.node_id = ne.node_id
                    )
                """),
                {"namespace": self.namespace},
            )

            # Delete edge embeddings linked to this doc via evidence table
            session.execute(
                text("""
                    DELETE FROM edge_embeddings ee
                    WHERE ee.namespace = :namespace
                    AND NOT EXISTS (
                        SELECT 1 FROM graph_edge_evidence gee
                        WHERE gee.namespace = ee.namespace
                        AND gee.source_id = ee.source_id AND gee.target_id = ee.target_id
                    )
                """),
                {"namespace": self.namespace},
            )

            session.commit()

    async def cleanup_orphan_embeddings(self):
        """Remove embeddings whose graph nodes/edges no longer exist.
        Safe to call on startup or periodically as maintenance.
        Note: edge_embeddings are now primarily cleaned via FK CASCADE from graph_edges.
        This method acts as a safety-net for edge cases (e.g. partial ingestion crashes)."""
        with self.Session() as session:
            # Remove node embeddings without corresponding graph_nodes
            result_nodes = session.execute(
                text("""
                    DELETE FROM node_embeddings ne
                    WHERE ne.namespace = :namespace
                    AND NOT EXISTS (
                        SELECT 1 FROM graph_nodes gn
                        WHERE gn.namespace = ne.namespace AND gn.node_id = ne.node_id
                    )
                """),
                {"namespace": self.namespace},
            )

            # Remove edge embeddings without corresponding graph_edges
            result_edges = session.execute(
                text("""
                    DELETE FROM edge_embeddings ee
                    WHERE ee.namespace = :namespace
                    AND NOT EXISTS (
                        SELECT 1 FROM graph_edges ge
                        WHERE ge.namespace = ee.namespace
                        AND ge.source_id = ee.source_id AND ge.target_id = ee.target_id
                    )
                """),
                {"namespace": self.namespace},
            )

            # Remove chunk embeddings without corresponding rag_documents
            result_chunks = session.execute(
                text("""
                    DELETE FROM chunk_embeddings ce
                    WHERE ce.namespace = :namespace
                    AND NOT EXISTS (
                        SELECT 1 FROM rag_documents rd
                        WHERE rd.namespace = ce.namespace AND rd.id = ce.chunk_id
                    )
                """),
                {"namespace": self.namespace},
            )

            session.commit()

            cleaned = result_nodes.rowcount + result_edges.rowcount + result_chunks.rowcount
            if cleaned > 0:
                logger.info(
                    f"Cleaned {cleaned} orphan embeddings "
                    f"(nodes={result_nodes.rowcount}, edges={result_edges.rowcount}, chunks={result_chunks.rowcount})"
                )
            return cleaned

    def _apply_query_instruction(self, query_text: str) -> str:
        """Prepend task instruction for instruction-aware models (Qwen3-Embedding).

        At query time, wrapping the text with 'Instruct: ...\nQuery: ...' aligns
        the embedding space to retrieval intent, yielding ~1-5% precision gain.
        This is NEVER called at ingest time (upsert calls embedding_func directly).
        """
        model_name = getattr(self.embedding_func, "model_name", None)
        if model_name and model_name in self.INSTRUCTION_AWARE_MODELS:
            return f"Instruct: {self.RETRIEVAL_INSTRUCTION}\nQuery: {query_text}"
        return query_text

    async def _get_cached_embedding(self, query_text: str):
        """Return cached embedding for query_text, or compute and cache it.

        Multiple VDB instances (entities, relationships, chunks) often embed
        the same text (keywords or original_query) within one request.
        This cache deduplicates those calls, reducing 6 API calls to 2.

        For instruction-aware models (Qwen3-Embedding), the query text is
        automatically wrapped with an Instruct prefix before embedding.
        """
        # Apply instruction prefix for instruction-aware models (query-time only)
        text_to_embed = self._apply_query_instruction(query_text)

        global _embedding_cache
        now = time.time()

        # Evict expired entries (lazy cleanup)
        expired = [k for k, (_, ts) in _embedding_cache.items() if now - ts > _EMBEDDING_CACHE_TTL]
        for k in expired:
            del _embedding_cache[k]

        # Cache uses the instructed text as key (same query → same embedding)
        if text_to_embed in _embedding_cache:
            emb, ts = _embedding_cache[text_to_embed]
            if now - ts <= _EMBEDDING_CACHE_TTL:
                logger.info(f"Embedding cache HIT for query: {query_text[:50]}...")
                return emb

        # Cache miss — call API with instructed text
        if text_to_embed != query_text:
            logger.info(f"Instruction-aware embedding: {text_to_embed[:80]}...")
        embedding = await self.embedding_func([text_to_embed])
        # Hard cap: evict oldest (FIFO) if the dict goes over the limit
        if len(_embedding_cache) >= _EMBEDDING_CACHE_MAX:
            _embedding_cache.pop(next(iter(_embedding_cache)))
        _embedding_cache[text_to_embed] = (embedding, now)
        return embedding

    async def batch_get_cached_embeddings(self, query_texts: list[str]):
        """Batch version of _get_cached_embedding to maximize vLLM/GPU throughput."""
        global _embedding_cache
        now = time.time()

        # Evict expired entries
        expired = [k for k, (_, ts) in _embedding_cache.items() if now - ts > _EMBEDDING_CACHE_TTL]
        for k in expired:
            del _embedding_cache[k]

        instructed_texts = [self._apply_query_instruction(t) for t in query_texts]
        missing_indices = []
        missing_texts = []

        results = [None] * len(query_texts)

        for i, text_to_embed in enumerate(instructed_texts):
            if text_to_embed in _embedding_cache:
                emb, ts = _embedding_cache[text_to_embed]
                if now - ts <= _EMBEDDING_CACHE_TTL:
                    results[i] = emb
                    continue
            missing_indices.append(i)
            missing_texts.append(text_to_embed)

        if missing_texts:
            logger.info(
                f"Batch embedding {len(missing_texts)} queries to maximize GPU throughput..."
            )
            embeddings = await self.embedding_func(missing_texts)
            for idx, text_to_embed, emb in zip(
                missing_indices, missing_texts, embeddings, strict=False
            ):
                if len(_embedding_cache) >= _EMBEDDING_CACHE_MAX:
                    _embedding_cache.pop(next(iter(_embedding_cache)))
                # embedding_func returns a list of embeddings. For batch size > 1, embeddings is a list.
                # However, our cache expects each entry to be a list containing a single embedding [emb],
                # because the original code does `embedding = await self.embedding_func([text])` and caches `embedding`.
                # So we must wrap `emb` in a list.
                wrapped_emb = [emb]
                _embedding_cache[text_to_embed] = (wrapped_emb, now)
                results[idx] = wrapped_emb

        return results

    async def query(
        self, query: str, top_k: int, document_ids: list[str] | None = None
    ) -> list[dict]:
        if not query or not isinstance(query, str) or not query.strip():
            return []

        embedding = await self._get_cached_embedding(query)

        try:
            emb_vector = embedding[0].tolist() if hasattr(embedding[0], "tolist") else embedding[0]
            emb_dim = len(emb_vector)

            with self.Session() as session:
                if self.storage_type == "edges":
                    if document_ids:
                        [int(d) for d in document_ids]
                        if self.namespace.endswith("_*"):
                            namespace_clause = "ee.namespace LIKE :namespace"
                            ns_val = self.namespace[:-1] + "%"
                        else:
                            namespace_clause = "ee.namespace = :namespace"
                            ns_val = self.namespace

                        doc_ids_str = ",".join(str(int(d)) for d in document_ids)
                        score_expr, order_expr = self._get_embedding_sql(
                            "ee.embedding", ":embedding"
                        )
                        stmt = text(f"""
                            SELECT DISTINCT ee.source_id, ee.target_id, ee.meta, {score_expr} as score
                            FROM edge_embeddings ee
                            JOIN graph_edge_evidence gee ON ee.namespace = gee.namespace AND ee.source_id = gee.source_id AND ee.target_id = gee.target_id
                            JOIN rag_documents rd ON gee.namespace = rd.namespace AND gee.doc_id = rd.id
                            WHERE {namespace_clause}
                            AND ee.model_name = :model_name
                            AND vector_dims(ee.embedding) = {emb_dim}
                            AND rd.parent_doc_id IN ({doc_ids_str})
                            ORDER BY score DESC
                            LIMIT :top_k
                        """)
                        result = session.execute(
                            stmt,
                            {
                                "namespace": ns_val,
                                "embedding": str(emb_vector),
                                "top_k": top_k,
                                "model_name": self._get_model_name(),
                            },
                        ).fetchall()
                    else:
                        if self.namespace.endswith("_*"):
                            namespace_clause = "namespace LIKE :namespace"
                            ns_val = self.namespace[:-1] + "%"
                        else:
                            namespace_clause = "namespace = :namespace"
                            ns_val = self.namespace

                        score_expr, order_expr = self._get_embedding_sql("embedding", ":embedding")
                        stmt = text(f"""
                            SELECT DISTINCT source_id, target_id, meta, {score_expr} as score
                            FROM edge_embeddings
                            WHERE {namespace_clause}
                            AND model_name = :model_name
                            AND vector_dims(embedding) = {emb_dim}
                            ORDER BY score DESC
                            LIMIT :top_k
                        """)
                        result = session.execute(
                            stmt,
                            {
                                "namespace": ns_val,
                                "embedding": str(emb_vector),
                                "top_k": top_k,
                                "model_name": self._get_model_name(),
                            },
                        ).fetchall()

                    return [
                        {
                            "src_id": row[0],
                            "tgt_id": row[1],
                            "meta": row[2],
                            "score": row[3],
                        }
                        for row in result
                    ]
                elif self.storage_type == "nodes":
                    if document_ids:
                        [int(d) for d in document_ids]
                        if self.namespace.endswith("_*"):
                            namespace_clause = "ne.namespace LIKE :namespace"
                            ns_val = self.namespace[:-1] + "%"
                        else:
                            namespace_clause = "ne.namespace = :namespace"
                            ns_val = self.namespace

                        doc_ids_str = ",".join(str(int(d)) for d in document_ids)
                        score_expr, order_expr = self._get_embedding_sql(
                            "ne.embedding", ":embedding"
                        )
                        stmt = text(f"""
                            SELECT DISTINCT ne.node_id, ne.meta, {score_expr} as score
                            FROM node_embeddings ne
                            JOIN graph_node_evidence gne ON ne.namespace = gne.namespace AND ne.node_id = gne.node_id
                            JOIN rag_documents rd ON gne.namespace = rd.namespace AND gne.doc_id = rd.id
                            WHERE {namespace_clause}
                            AND ne.model_name = :model_name
                            AND vector_dims(ne.embedding) = {emb_dim}
                            AND rd.parent_doc_id IN ({doc_ids_str})
                            ORDER BY score DESC
                            LIMIT :top_k
                        """)
                        result = session.execute(
                            stmt,
                            {
                                "namespace": ns_val,
                                "embedding": str(emb_vector),
                                "top_k": top_k,
                                "model_name": self._get_model_name(),
                            },
                        ).fetchall()
                    else:
                        if self.namespace.endswith("_*"):
                            namespace_clause = "namespace LIKE :namespace"
                            ns_val = self.namespace[:-1] + "%"
                        else:
                            namespace_clause = "namespace = :namespace"
                            ns_val = self.namespace

                        score_expr, order_expr = self._get_embedding_sql("embedding", ":embedding")
                        stmt = text(f"""
                            SELECT DISTINCT node_id, meta, {score_expr} as score
                            FROM node_embeddings
                            WHERE {namespace_clause}
                            AND model_name = :model_name
                            AND vector_dims(embedding) = {emb_dim}
                            ORDER BY score DESC
                            LIMIT :top_k
                        """)
                        result = session.execute(
                            stmt,
                            {
                                "namespace": ns_val,
                                "embedding": str(emb_vector),
                                "top_k": top_k,
                                "model_name": self._get_model_name(),
                            },
                        ).fetchall()

                    return [
                        {"entity_name": row[0], "meta": row[1], "score": row[2]} for row in result
                    ]
                else:
                    if self.namespace.endswith("_*"):
                        where_clause = f"ce.namespace LIKE :namespace AND ce.model_name = :model_name AND vector_dims(ce.embedding) = {emb_dim}"
                        ns_val = self.namespace[:-1] + "%"
                    else:
                        where_clause = f"ce.namespace = :namespace AND ce.model_name = :model_name AND vector_dims(ce.embedding) = {emb_dim}"
                        ns_val = self.namespace

                    if document_ids:
                        doc_ids_str = ",".join(str(int(d)) for d in document_ids)
                        where_clause += f" AND rd.parent_doc_id IN ({doc_ids_str})"

                    score_expr, order_expr = self._get_embedding_sql("ce.embedding", ":embedding")
                    stmt = text(f"""
                        SELECT ce.doc_id, ce.chunk_index, rd.content, ce.meta, {score_expr} as score, ce.page_number, rd.parent_doc_id
                        FROM chunk_embeddings ce
                        JOIN rag_documents rd ON ce.chunk_id = rd.id AND ce.namespace = rd.namespace
                        WHERE {where_clause}
                        ORDER BY {order_expr}
                        LIMIT :top_k
                    """)

                    params_dict = {
                        "namespace": ns_val,
                        "embedding": str(emb_vector),
                        "top_k": top_k,
                        "model_name": self._get_model_name(),
                    }

                    result = session.execute(stmt, params_dict).fetchall()

                    return [
                        {
                            "id": f"{row[0]}_{row[1]}",
                            "doc_id": row[0],
                            "full_doc_id": row[0],
                            "content": row[2],
                            "meta": row[3],
                            "score": row[4],
                            "page_number": row[5],
                            "parent_doc_id": row[6],
                            "document_id": row[6],
                        }
                        for row in result
                    ]
        except Exception as e:
            import traceback

            traceback.print_exc()
            logger.error(f"Error in query: {e}")
            return []

    async def delete_entity(self, entity_name: str):
        pass

    async def delete_relation(self, entity_name: str):
        pass

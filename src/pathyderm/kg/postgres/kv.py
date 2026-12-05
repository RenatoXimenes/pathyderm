import json
import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import String, cast, delete, select, text

from pathyderm.db.session import SessionLocal, get_engine
from pathyderm.lib.base import BaseKVStorage
from pathyderm.lib.utils import logger

from .models import RagDocument
from .utils import run_in_executor

# Ordered from most specific to most generic to avoid false-positive capture.
# Groups: structured process number, UUID, formatted IDs,
#         long digit-only IDs, hex hash (32+), 8+ digit run.
_IDENTIFIER_RE = re.compile(
    r"\d{7}-\d{2}\.\d{4}\.\d\.\d{2}\.\d{4}"
    r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
    r"|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}"
    r"|\d{3}\.\d{3}\.\d{3}-\d{2}"
    r"|\b\d{14}\b"
    r"|\b\d{11}\b"
    r"|[0-9a-fA-F]{32,}"
    r"|\b\d{8,}\b"
)

_LEXICAL_TOKEN_RE = re.compile(r"[\wÀ-ÿ]+", re.UNICODE)


def _normalize_lexical_tokens(text_value: str) -> list[str]:
    """Return generic lexical tokens useful for candidate coverage scoring."""
    if not text_value:
        return []
    tokens: list[str] = []
    for raw in _LEXICAL_TOKEN_RE.findall(text_value.lower()):
        if len(raw) < 3:
            continue
        if raw.isdigit() or _IDENTIFIER_RE.fullmatch(raw):
            continue
        tokens.append(raw)
    return tokens


def _rerank_or_candidates(query: str, rows: list[Any], limit: int) -> list[Any]:
    """Rerank broad OR matches by rare query-term coverage within the pool.

    PostgreSQL's OR fallback is intentionally high-recall, but ts_rank alone tends
    to overvalue generic matches in long questions. This second pass is domain
    agnostic: it rewards candidates that cover more of the informative query
    terms, with terms that are rarer among the candidate pool carrying more
    weight. No corpus-specific vocabulary or answer-format assumptions.
    """
    query_terms = list(dict.fromkeys(_normalize_lexical_tokens(query)))
    if not query_terms or len(rows) <= limit:
        return rows[:limit]

    doc_term_sets: list[set[str]] = []
    df = dict.fromkeys(query_terms, 0)
    for row in rows:
        terms = set(_normalize_lexical_tokens(row[1] or ""))
        doc_term_sets.append(terms)
        for term in query_terms:
            if term in terms:
                df[term] += 1

    n = max(len(rows), 1)
    weights = {term: 1.0 + (n / (1 + df_count)) for term, df_count in df.items()}
    total_weight = sum(weights.values()) or 1.0

    scored = []
    for idx, row in enumerate(rows):
        terms = doc_term_sets[idx]
        coverage = sum(weights[t] for t in query_terms if t in terms) / total_weight
        base_score = float(row[4] or 0.0)
        # Keep database rank as a tie-breaker, but let multi-term coverage lead.
        scored.append((coverage, base_score, row))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [row for _, _, row in scored[:limit]]


@dataclass
class PostgresKVStorage(BaseKVStorage):
    storage_mode: str = "kv"  # "kv" or "full_docs"

    def __post_init__(self):
        self.engine = get_engine()
        self.Session = SessionLocal

    async def all_keys(self) -> list[str]:
        def _sync_all_keys():
            with self.Session() as session:
                result = session.execute(
                    select(RagDocument.id).where(RagDocument.namespace == self.namespace)
                )
                keys = [row[0] for row in result]
                return keys

        return await run_in_executor(_sync_all_keys)

    async def get_by_id(self, id: str) -> Any | None:
        def _sync_get_by_id():
            safe_id = str(id)
            with self.Session() as session:
                # Explicit cast to prevent "text = integer" when LLM passes numeric IDs
                id_filter = RagDocument.id == cast(safe_id, String)
                if self.namespace.endswith("_*"):
                    ns_prefix = self.namespace[:-1] + "%"
                    query = select(
                        RagDocument.content, RagDocument.meta, RagDocument.parent_doc_id
                    ).where(RagDocument.namespace.like(ns_prefix), id_filter)
                else:
                    query = select(
                        RagDocument.content, RagDocument.meta, RagDocument.parent_doc_id
                    ).where(RagDocument.namespace == self.namespace, id_filter)

                result = session.execute(query).first()
                if result:
                    data = (
                        json.loads(json.dumps(result[1]))
                        if isinstance(result[1], dict)
                        else result[1]
                    )
                    return {
                        "content": result[0],
                        "parent_doc_id": result[2],
                        "document_id": result[2],
                        **(data or {}),
                    }
                return None

        return await run_in_executor(_sync_get_by_id)

    async def get_by_ids(
        self, ids: list[str], fields: list[str] | None = None
    ) -> list[dict | None]:
        if not ids:
            return []

        def _sync_get_by_ids():
            safe_ids = [str(i) for i in ids]
            with self.Session() as session:
                id_filter = cast(RagDocument.id, String).in_(safe_ids)
                if self.namespace.endswith("_*"):
                    ns_prefix = self.namespace[:-1] + "%"
                    query = select(
                        RagDocument.id,
                        RagDocument.content,
                        RagDocument.meta,
                        RagDocument.parent_doc_id,
                    ).where(
                        RagDocument.namespace.like(ns_prefix),
                        id_filter,
                    )
                else:
                    query = select(
                        RagDocument.id,
                        RagDocument.content,
                        RagDocument.meta,
                        RagDocument.parent_doc_id,
                    ).where(
                        RagDocument.namespace == self.namespace,
                        id_filter,
                    )

                rows = session.execute(query).all()

                # Build lookup dict: id → data
                lookup = {}
                for row in rows:
                    data = json.loads(json.dumps(row[2])) if isinstance(row[2], dict) else row[2]
                    lookup[row[0]] = {
                        "content": row[1],
                        "parent_doc_id": row[3],
                        "document_id": row[3],
                        **(data or {}),
                    }

                # Return in same order as input ids, None for missing
                return [lookup.get(id) for id in ids]

        return await run_in_executor(_sync_get_by_ids)

    async def filter_keys(self, data: list[str]) -> set[str]:
        all_keys = await self.all_keys()
        return {k for k in data if k not in all_keys}

    async def upsert(self, data: dict[str, Any]):
        def _sync_upsert():
            with self.Session() as session:
                for _i, (key, value) in enumerate(data.items()):
                    doc_content = value.get("content", "")
                    if "\x00" in doc_content:
                        logger.warning(f"Found NUL char in content for doc {key}, sanitizing...")
                        doc_content = doc_content.replace("\x00", "")

                    parent_doc_id = value.get("document_id") or value.get("full_doc_id")
                    try:
                        parent_doc_id = int(parent_doc_id) if parent_doc_id is not None else None
                    except ValueError:
                        parent_doc_id = None

                    doc_meta = {
                        k: v
                        for k, v in value.items()
                        if k not in ["content", "document_id", "full_doc_id"]
                    }

                    stmt = text(
                        "INSERT INTO rag_documents (namespace, id, parent_doc_id, content, meta) VALUES (:namespace, :id, :parent_doc_id, :content, :meta) "
                        "ON CONFLICT (namespace, id) DO UPDATE SET content = :content, meta = :meta, parent_doc_id = :parent_doc_id"
                    )
                    session.execute(
                        stmt,
                        {
                            "namespace": self.namespace,
                            "id": key,
                            "parent_doc_id": parent_doc_id,
                            "content": doc_content,
                            "meta": json.dumps(doc_meta),
                        },
                    )

                session.commit()

        await run_in_executor(_sync_upsert)

    async def delete(self, ids: list[str]):
        with self.Session() as session:
            stmt = text("DELETE FROM rag_documents WHERE namespace = :namespace AND id = ANY(:ids)")
            session.execute(stmt, {"namespace": self.namespace, "ids": ids})
            session.commit()

    async def delete_by_parent_id(self, parent_doc_id: int) -> list[str]:
        deleted_ids = []
        with self.Session() as session:
            if self.storage_mode == "full_docs":
                try:
                    pid = int(parent_doc_id)
                except (ValueError, TypeError):
                    logger.warning(f"Invalid parent_doc_id for delete: {parent_doc_id}")
                    return []

                stmt = (
                    delete(RagDocument)
                    .where(
                        RagDocument.namespace == self.namespace,
                        RagDocument.parent_doc_id == pid,
                    )
                    .returning(RagDocument.id)
                )

                result = session.execute(stmt)
                deleted_ids = [row[0] for row in result]
            session.commit()
        return deleted_ids

    async def delete_by_doc_id(self, doc_id: str):
        with self.Session() as session:
            stmt = text(
                "DELETE FROM rag_documents WHERE namespace = :namespace AND meta->>'full_doc_id' = :doc_id"
            )
            session.execute(stmt, {"namespace": self.namespace, "doc_id": doc_id})
            session.commit()

    async def drop(self):
        with self.Session() as session:
            session.execute(delete(RagDocument).where(RagDocument.namespace == self.namespace))
            session.commit()

    async def full_text_search(
        self, query: str, top_k: int = 10, document_ids: list[str] | None = None
    ) -> list[dict]:
        """BM25-style full-text search using PostgreSQL tsvector with
        websearch_to_tsquery (handles phrases, OR/NOT, punctuation natively).

        Trigram ILIKE is only used as a FALLBACK when FTS returns zero
        results AND the query contains an identifier token (structured ID,
        UUID, hash). Activating trigram in parallel with FTS would pollute
        results for natural-language questions that happen to mention a
        process number — the trigram channel orders by arbitrary rd.id and
        dominates RRF when FTS is sparse.
        """
        if not query or not query.strip():
            return []

        def _sync_fts():
            with self.Session() as session:
                if self.namespace.endswith("_*"):
                    ns_clause = "rd.namespace LIKE :namespace"
                    ns_val = self.namespace[:-1] + "%"
                else:
                    ns_clause = "rd.namespace = :namespace"
                    ns_val = self.namespace

                doc_filter = ""
                if document_ids:
                    doc_filter = "AND rd.parent_doc_id = ANY(:document_ids)"

                params: dict = {
                    "namespace": ns_val,
                    "query": query,
                    "top_k": top_k,
                }
                if document_ids:
                    params["document_ids"] = [int(d) for d in document_ids]

                stmt = text(f"""
                    SELECT
                        rd.id, rd.content, rd.meta, rd.parent_doc_id,
                        ts_rank_cd(rd.content_tsv,
                            websearch_to_tsquery('portuguese', :query)) AS score,
                        ce.chunk_index, ce.page_number AS ce_page
                    FROM rag_documents rd
                    JOIN chunk_embeddings ce
                        ON ce.chunk_id = rd.id AND ce.namespace = rd.namespace
                    WHERE {ns_clause}
                    AND rd.content_tsv @@ websearch_to_tsquery('portuguese', :query)
                    {doc_filter}
                    ORDER BY score DESC
                    LIMIT :top_k
                """)
                source = "bm25"
                result = session.execute(stmt, params).fetchall()

                # OR-expansion fallback: when the default AND semantics of
                # websearch_to_tsquery is too strict for long natural-language
                # questions (15+ lexemes ANDed), retry with '|' between
                # lexemes. Strictly additive: only runs when the AND pass
                # returned zero. Uses plainto_tsquery to get a clean '&' list
                # then rewrites to '|'.
                if not result:
                    query_tokens = query.strip().split()
                    if len(query_tokens) > 4:
                        or_pool_k = max(top_k * 8, 50)
                        params["or_pool_k"] = or_pool_k
                        stmt_or = text(f"""
                            WITH orq AS (
                                SELECT replace(
                                    plainto_tsquery('portuguese', :query)::text,
                                    ' & ', ' | '
                                )::tsquery AS q
                            )
                            SELECT
                                rd.id, rd.content, rd.meta, rd.parent_doc_id,
                                ts_rank_cd(rd.content_tsv, (SELECT q FROM orq)) AS score,
                                ce.chunk_index, ce.page_number AS ce_page
                            FROM rag_documents rd
                            JOIN chunk_embeddings ce
                                ON ce.chunk_id = rd.id AND ce.namespace = rd.namespace
                            WHERE {ns_clause}
                            AND rd.content_tsv @@ (SELECT q FROM orq)
                            {doc_filter}
                            ORDER BY score DESC
                            LIMIT :or_pool_k
                        """)
                        result = session.execute(stmt_or, params).fetchall()
                        if result:
                            source = "bm25_or"
                            before_rerank = len(result)
                            result = _rerank_or_candidates(query, result, top_k)
                            logger.info(
                                f"[BM25-OR] AND pass empty, OR-expansion pool "
                                f"{before_rerank} → {len(result)} rows after lexical coverage rerank"
                            )

                # Trigram fallback: only when FTS (AND + OR) returns nothing
                # AND the query is SHORT with an identifier token (i.e. an
                # intentional structured identifier lookup,
                # not a long natural-language question that happens to mention
                # a process number).
                if not result:
                    identifiers = _IDENTIFIER_RE.findall(query)
                    query_tokens = query.strip().split()
                    if identifiers and len(query_tokens) <= 4:
                        trgm_pattern = f"%{identifiers[0]}%"
                        params["trgm_pattern"] = trgm_pattern
                        stmt_trgm = text(f"""
                            SELECT
                                rd.id, rd.content, rd.meta, rd.parent_doc_id,
                                1.0 AS score,
                                ce.chunk_index, ce.page_number AS ce_page
                            FROM rag_documents rd
                            JOIN chunk_embeddings ce
                                ON ce.chunk_id = rd.id AND ce.namespace = rd.namespace
                            WHERE {ns_clause}
                            AND rd.content ILIKE :trgm_pattern
                            {doc_filter}
                            LIMIT :top_k
                        """)
                        result = session.execute(stmt_trgm, params).fetchall()
                        if result:
                            source = "trigram_fallback"
                            logger.info(
                                f"[TrigramFallback] FTS empty, trgm='{trgm_pattern}' "
                                f"→ {len(result)} rows"
                            )

                if not result:
                    return []

                rows_out = []
                seen_ids: set[str] = set()
                for row in result:
                    doc_id = row[0]
                    content = row[1]
                    meta = row[2] if isinstance(row[2], dict) else {}
                    parent_doc_id = row[3]
                    score = float(row[4])
                    chunk_index = row[5]
                    ce_page = row[6]

                    full_doc_id = meta.get("full_doc_id")
                    if not full_doc_id and isinstance(doc_id, str) and "::" in doc_id:
                        full_doc_id = doc_id.split("::", 1)[0]
                    if not full_doc_id:
                        full_doc_id = doc_id

                    result_id = f"{doc_id}_{chunk_index}" if chunk_index is not None else doc_id
                    if result_id in seen_ids:
                        continue
                    seen_ids.add(result_id)

                    page_number = ce_page if ce_page is not None else meta.get("page_number", [1])

                    rows_out.append(
                        {
                            "id": result_id,
                            "doc_id": doc_id,
                            "full_doc_id": full_doc_id,
                            "chunk_id": doc_id,
                            "source_chunk_id": doc_id,
                            "content": content,
                            "meta": meta,
                            "score": score,
                            "page_number": page_number,
                            "start_line": meta.get("start_line"),
                            "end_line": meta.get("end_line"),
                            "filename": meta.get("filename"),
                            "source_filename": meta.get("filename"),
                            "parent_doc_id": parent_doc_id,
                            "document_id": parent_doc_id,
                            "source": source,
                        }
                    )

                return rows_out

        return await run_in_executor(_sync_fts)

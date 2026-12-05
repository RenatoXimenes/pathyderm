# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
import re as _re_module
import warnings

from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
    TextChunkSchema,
)
from pathyderm.lib.prompts import get_prompt
from pathyderm.lib.utils import compute_mdhash_id, logger
from pathyderm.retrieval.global_search import _get_edge_data
from pathyderm.retrieval.local_search import _get_node_data
from pathyderm.retrieval.vector_search import _get_chunk_data


async def _build_query_context(
    query: list,
    knowledge_graph_inst: BaseGraphStorage,
    entities_vdb: BaseVectorStorage,
    relationships_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
    full_docs_db: BaseKVStorage = None,
    chunks_vdb: BaseVectorStorage = None,
    original_query: str = "",
    start_doc_id: int = 0,
    global_config: dict | None = None,
    expansion_queries: list[str] | None = None,
    on_step=None,
):
    import time as _cb_time

    _cb_t0 = _cb_time.time()
    ll_entities_context, ll_relations_context, ll_text_units_context = "", "", ""
    hl_entities_context, hl_relations_context, hl_text_units_context = "", "", ""
    chunk_text_units = []
    # R2: Aggregated telemetry by query — signals that import pro debug.
    _bm25_source: str | None = None  # "bm25" | "bm25_or" | "trigram_fallback"
    _rerank_applied: bool = False
    _bm25_rescue_count: int = 0
    _ft_count: int = 0
    _ft_facts: list[dict] = []  # captured for debug surface (sent in retrieval meta)
    _kw_top_k = _direct_top_k = _bm25_top_k = 0

    ll_kewwords, hl_keywrds = query[0], query[1]
    if hl_keywrds is None:
        hl_keywrds = ""  # Skip global search when not needed

    import asyncio as _aio

    # Pre-warm embedding cache: compute unique query embeddings once before
    # dispatching parallel searches. This avoids 6 redundant API calls
    # (each VDB.query() embeds the same text) by caching them upfront.
    unique_texts = set()
    if ll_kewwords:
        unique_texts.add(ll_kewwords)
    if hl_keywrds:
        unique_texts.add(hl_keywrds)
    if original_query:
        unique_texts.add(original_query)

    import time as _cb_time

    _embedding_api_time = 0.0
    _db_search_time = 0.0

    if unique_texts and entities_vdb is not None:
        from pathyderm.kg.postgres.vector import (
            _embedding_cache,
        )

        texts_to_embed = [t for t in unique_texts if t not in _embedding_cache]
        if texts_to_embed:
            # Pre-warm in BATCH is CRITICAL for high competition: instead of N requests
            # competitors of size 1 for vLLM (who bottle the inference),
            # sends 1 request with batch_size=N, greatly increasing the GPU throughput.
            _emb_t0 = _cb_time.time()
            try:
                if on_step:
                    await on_step(
                        {
                            "id": "embedding_api",
                            "title": "Generating query vectors",
                            "status": "in_progress",
                        }
                    )
                await entities_vdb.batch_get_cached_embeddings(texts_to_embed)
                logger.info(
                    f"Pre-warmed embedding cache with {len(texts_to_embed)} unique texts (Batch Mode)"
                )
                if on_step:
                    await on_step({"id": "embedding_api", "status": "completed"})
            except Exception as e:
                logger.warning(
                    f"Pre-warm embedding cache failed for batch of {len(texts_to_embed)} texts "
                    f"(ex: {type(e).__name__}: {str(e)[:100]}). "
                    f"Pipeline continues with lazy embedding."
                )
            _embedding_api_time = _cb_time.time() - _emb_t0

    # Build tasks for parallel execution
    _node_task = None
    _edge_task = None
    _chunk_kw_task = None
    _chunk_direct_task = None
    # Safety-net: run original_query through graph channels when it differs from keywords.
    # PERF GUARD: Safety-net duplicates the expensive DFS-3 path traversal.
    # Skip it when original_query and keywords share >50% of terms (redundant work).
    _node_task_safe = None
    _edge_task_safe = None

    def _term_overlap(a: str, b: str) -> float:
        """Jaccard similarity of word sets (case-insensitive)."""
        sa = set(a.strip().lower().split())
        sb = set(b.strip().lower().split())
        if not sa or not sb:
            return 0.0
        return len(sa & sb) / len(sa | sb)

    _has_safety_net = (
        original_query
        and original_query.strip().lower() != ll_kewwords.strip().lower()
        and _term_overlap(original_query, ll_kewwords) < 0.5
    )

    if query_param.only_need_prompt:
        return "", [], None

    from dataclasses import replace as dataclass_replace

    _cross_encoder_model_for_multiplier = (
        (global_config or {}).get("addon_params", {}).get("cross_encoder_model")
    )
    # The Saliency filter requires a larger candidate pool to be effective.
    # If the reranker is enabled, fetch 6x candidates from the base retrievers.
    # Override via addon_params.retrieval_multiplier — 6x is the sweet spot for
    # mmarcho-mMiniLMv2-L12: wide recall without bursting inference latency.
    _retrieval_multiplier = (
        int((global_config or {}).get("addon_params", {}).get("retrieval_multiplier", 6))
        if (_cross_encoder_model_for_multiplier and original_query)
        else 1
    )
    logger.info(
        "[RetrievalConfig] "
        f"mode={query_param.mode} top_k={query_param.top_k} "
        f"max_text_tokens={query_param.max_token_for_text_unit} "
        f"cross_encoder={_cross_encoder_model_for_multiplier or 'OFF'} "
        f"multiplier={_retrieval_multiplier} "
        f"doc_filter={len(query_param.document_ids or [])}"
    )

    # Local Search
    if query_param.mode in ["local", "hybrid"]:
        # When keywords are empty but we have original_query, use it directly.
        # The VDB does semantic embedding search — it works with any text, not just keywords.
        # (Same fallback pattern as LightRAG kg_query L3257)
        _ll_search_text = ll_kewwords if ll_kewwords else original_query
        if not _ll_search_text:
            ll_entities_context, ll_relations_context, ll_text_units_context = (
                "",
                "",
                "",
            )
            warnings.warn(
                "Low Level context is None. Return empty Low entity/relationship/source",
                stacklevel=1,
            )
            query_param.mode = "global"
        else:
            if not ll_kewwords:
                logger.info("LL keywords empty — using original_query for local search")
            _node_task = _aio.ensure_future(
                _get_node_data(
                    _ll_search_text,
                    knowledge_graph_inst,
                    entities_vdb,
                    text_chunks_db,
                    query_param,
                    full_docs_db,
                    original_query=original_query,
                    global_config=global_config,
                )
            )
            # Safety net: also search entities with the original user question
            if _has_safety_net:
                _node_task_safe = _aio.ensure_future(
                    _get_node_data(
                        original_query,
                        knowledge_graph_inst,
                        entities_vdb,
                        text_chunks_db,
                        query_param,
                        full_docs_db,
                        original_query=original_query,
                        global_config=global_config,
                    )
                )

    # Global Search
    if query_param.mode in ["hybrid"]:
        _hl_search_text = hl_keywrds if hl_keywrds else original_query
        if not _hl_search_text:
            hl_entities_context, hl_relations_context, hl_text_units_context = (
                "",
                "",
                "",
            )
            warnings.warn(
                "High Level context is None. Return empty High entity/relationship/source",
                stacklevel=1,
            )
            query_param.mode = "local"
        else:
            if not hl_keywrds:
                logger.info("HL keywords empty — using original_query for global search")
            _edge_task = _aio.ensure_future(
                _get_edge_data(
                    _hl_search_text,
                    knowledge_graph_inst,
                    relationships_vdb,
                    text_chunks_db,
                    query_param,
                    full_docs_db,
                    original_query=original_query,
                )
            )
            # Safety net: also search relationships with the original user question
            if _has_safety_net:
                _edge_task_safe = _aio.ensure_future(
                    _get_edge_data(
                        original_query,
                        knowledge_graph_inst,
                        relationships_vdb,
                        text_chunks_db,
                        query_param,
                        full_docs_db,
                        original_query=original_query,
                    )
                )

    # Chunk Search (keyword-based)
    if chunks_vdb is not None:
        _kw_top_k = (query_param.top_k or 50) * _retrieval_multiplier
        kw_param = dataclass_replace(query_param, top_k=_kw_top_k)
        _chunk_kw_task = _aio.ensure_future(
            _get_chunk_data(ll_kewwords, chunks_vdb, text_chunks_db, kw_param)
        )

    # Direct query chunk search
    if chunks_vdb is not None and original_query:
        _direct_top_k = (query_param.top_k or 50) * _retrieval_multiplier
        direct_param = dataclass_replace(query_param, top_k=_direct_top_k)
        _chunk_direct_task = _aio.ensure_future(
            _get_chunk_data(original_query, chunks_vdb, text_chunks_db, direct_param)
        )

    # Await all tasks in parallel
    pending = [
        t
        for t in [
            _node_task,
            _edge_task,
            _chunk_kw_task,
            _chunk_direct_task,
            _node_task_safe,
            _edge_task_safe,
        ]
        if t is not None
    ]
    if pending:
        # return_exceptions=True: partial failure in 1 of the channels (timeout vector,
        # graph error, etc.) DO NOT kill entire query. Each result() below
        # continues to be able to launch — local try/except preserves channels that
        # They've run and broadcast warning for what's failed.
        _db_t0 = _cb_time.time()
        if on_step:
            await on_step(
                {
                    "id": "db_search",
                    "title": "Pesquisando no Banco Vetorial e Grafo",
                    "status": "in_progress",
                }
            )
        await _aio.gather(*pending, return_exceptions=True)
        if on_step:
            await on_step({"id": "db_search", "status": "completed"})
        _db_search_time = _cb_time.time() - _db_t0

    # Collect results
    if _node_task is not None:
        try:
            (
                ll_entities_context,
                ll_relations_context,
                ll_text_units_context,
                ll_text_units_raw,
            ) = _node_task.result()
        except Exception as e:
            logger.warning(f"Node (low-level graph) search failed: {type(e).__name__}: {e}")
            ll_entities_context = ll_relations_context = ll_text_units_context = ""

    if _edge_task is not None:
        try:
            (
                hl_entities_context,
                hl_relations_context,
                hl_text_units_context,
                hl_text_units_raw,
            ) = _edge_task.result()
            if (
                hl_entities_context == ""
                and hl_relations_context == ""
                and hl_text_units_context == ""
            ):
                logger.warn("No high level context found. Switching to local mode.")
                query_param.mode = "local"
        except Exception as e:
            logger.warning(f"Edge (high-level graph) search failed: {type(e).__name__}: {e}")
            hl_entities_context = hl_relations_context = hl_text_units_context = ""
            query_param.mode = "local"

    # --- Safety-net graph results: merge with main results (CSV dedup) ---
    def _merge_csv_context(main_ctx: str, safe_ctx: str) -> str:
        """Append safety-net CSV rows to main context, skipping duplicate rows."""
        if not safe_ctx or not safe_ctx.strip():
            return main_ctx
        if not main_ctx or not main_ctx.strip():
            return safe_ctx
        main_lines = set(main_ctx.strip().split("\n"))
        safe_lines = safe_ctx.strip().split("\n")
        # Skip header row (first line) from safety-net
        new_lines = [ln for ln in safe_lines[1:] if ln not in main_lines]
        if new_lines:
            logger.info(f"Safety-net added {len(new_lines)} new graph context rows")
            return main_ctx.rstrip() + "\n" + "\n".join(new_lines)
        return main_ctx

    if _node_task_safe is not None:
        try:
            (
                safe_ll_entities,
                safe_ll_relations,
                safe_ll_text_units,
                _safe_raw,
            ) = _node_task_safe.result()
            ll_entities_context = _merge_csv_context(ll_entities_context, safe_ll_entities)
            ll_relations_context = _merge_csv_context(ll_relations_context, safe_ll_relations)
            ll_text_units_context = _merge_csv_context(ll_text_units_context, safe_ll_text_units)
        except Exception as e:
            logger.warning(f"Safety-net node search failed (non-critical): {e}")

    if _edge_task_safe is not None:
        try:
            (
                safe_hl_entities,
                safe_hl_relations,
                safe_hl_text_units,
                _safe_raw,
            ) = _edge_task_safe.result()
            hl_entities_context = _merge_csv_context(hl_entities_context, safe_hl_entities)
            hl_relations_context = _merge_csv_context(hl_relations_context, safe_hl_relations)
            hl_text_units_context = _merge_csv_context(hl_text_units_context, safe_hl_text_units)
        except Exception as e:
            logger.warning(f"Safety-net edge search failed (non-critical): {e}")

    # Chunk keyword results
    if _chunk_kw_task is not None:
        try:
            chunk_text_units = _chunk_kw_task.result()
            logger.info(f"Chunk keyword query found {len(chunk_text_units)} text units")
        except Exception as e:
            logger.warning(f"Chunk keyword search failed: {type(e).__name__}: {e}")
            chunk_text_units = []

    # Direct query results — deduplicate against keyword chunks
    direct_query_units = []
    if _chunk_direct_task is not None:
        try:
            direct_results = _chunk_direct_task.result()
        except Exception as e:
            logger.warning(f"Direct chunk search failed: {type(e).__name__}: {e}")
            direct_results = []
        seen_keyword_chunks = set()
        for t in chunk_text_units:
            cid = t.get("chunk_id") or t.get("source_chunk_id")
            if not cid:
                cid = compute_mdhash_id(t.get("content", ""), prefix="chunk-")
            seen_keyword_chunks.add(cid)

        for t in direct_results:
            cid = t.get("chunk_id") or t.get("source_chunk_id")
            if not cid:
                cid = compute_mdhash_id(t.get("content", ""), prefix="chunk-")
            if cid not in seen_keyword_chunks:
                direct_query_units.append(t)
                seen_keyword_chunks.add(cid)

        if direct_query_units:
            logger.info(f"Direct query search found {len(direct_query_units)} additional chunks")
            chunk_text_units.extend(direct_query_units)

    # BM25 Full-Text Search — lexical match safety net
    # Catches exact terms (section labels, structured identifiers) that
    # embedding-based search misses due to semantic "fuzzification".
    #
    # DUAL fusion strategy RRF:
    #  (a) BM25 with KEYWORDS (ll+hl): focuses on discriminative terms, AND
    #      plus and ts_rank_cd does not dilute by doc_len.
    #  (b) BM25 with COMPLETE QUERY: preserves literal IDs/UUIDs/hashes and
    #      keeps active the 3rd fallback layer (ILIKE trigram in kv.py),
    #      that only shoots when the original chery contains identifier.
    #  → Reciprocal fusion Rank Fusion (k=60), dedup by chunk_id.
    # Embedding (vector search) continues with original_query — already captured
    # the complete semantics via Qwen3-Embedding instruction-aware.
    bm25_text_units = []
    if text_chunks_db is not None:
        _bm25_top_k = (
            max(query_param.top_k, 10) if query_param.top_k else 10
        ) * _retrieval_multiplier
        # (a) keywords-only — only wheel if intent extracted something
        _bm25_kw_query = " ".join(s for s in (ll_kewwords, hl_keywrds) if s).strip()
        # (b) complete query — always spins when there is original_query
        _bm25_full_query = original_query or ""
        # Skip doubling if the two strings are equal (intent empty).
        _run_kw = bool(_bm25_kw_query) and _bm25_kw_query != _bm25_full_query
        _run_full = bool(_bm25_full_query)

        async def _do_fts(q: str):
            try:
                return await text_chunks_db.full_text_search(
                    q,
                    top_k=_bm25_top_k,
                    document_ids=query_param.document_ids,
                )
            except Exception as e:
                logger.warning(f"BM25 search failed for '{q[:60]}…': {e}")
                return []

        _kw_results: list[dict] = []
        _full_results: list[dict] = []
        if _run_kw and _run_full:
            _kw_results, _full_results = await _aio.gather(
                _do_fts(_bm25_kw_query), _do_fts(_bm25_full_query)
            )
        elif _run_kw:
            _kw_results = await _do_fts(_bm25_kw_query)
        elif _run_full:
            _full_results = await _do_fts(_bm25_full_query)

        if _kw_results or _full_results:
            # RRF fusion. k=60 is the default of literature (Cormack 2009).
            _rrf_k = 60
            _scores: dict[str, float] = {}
            _by_id: dict[str, dict] = {}
            for ranked in (_kw_results, _full_results):
                for rank, row in enumerate(ranked):
                    cid = row.get("chunk_id") or row.get("doc_id") or row.get("id")
                    if not cid:
                        continue
                    _scores[cid] = _scores.get(cid, 0.0) + 1.0 / (_rrf_k + rank + 1)
                    if cid not in _by_id:
                        _by_id[cid] = row
            _fused = sorted(
                _by_id.values(),
                key=lambda r: _scores.get(r.get("chunk_id") or r.get("doc_id") or r.get("id"), 0),
                reverse=True,
            )[:_bm25_top_k]
            for r in _fused:
                cid = r.get("chunk_id") or r.get("doc_id") or r.get("id")
                r["score"] = _scores.get(cid, 0.0)
            # Source label: prefer more specific (trigram > bm25_or > bm25)
            _src_priority = {"trigram_fallback": 3, "bm25_or": 2, "bm25": 1}
            _seen_srcs = {r.get("source", "bm25") for r in _fused}
            _bm25_source = max(_seen_srcs, key=lambda s: _src_priority.get(s, 0))
            bm25_text_units = _fused
            logger.info(
                f"BM25 dual+RRF: kw={len(_kw_results)} full={len(_full_results)} "
                f"→ {len(_fused)} fused (source={_bm25_source})"
            )

    # ── Query Decomposition Expansion (Week 2, multi-hop) ──
    # When expansion_queries is supplied (from query_decomposition.py),
    # EXTRA vector_search + BM25 runs in parallel for each sub-query
    # and merges into the existing pools via RRF. DO NOT replicate graph or reranker
    # (which are expensive) — only the light channels.
    #
    # Inspired by multi-query expansion (classical IR technique).
    # Cost: ~+1 embedding + 1 BM25 SQL per sub-query.
    if expansion_queries and len(expansion_queries) > 0:
        try:
            _exp_top_k_per_q = max(5, (query_param.top_k or 20) // 2)

            async def _expand_one_query(eq: str):
                """For a sub-query: vector + BM25 in parallel."""
                _v_task = None
                _b_task = None
                if chunks_vdb is not None and eq:
                    eq_param = dataclass_replace(query_param, top_k=_exp_top_k_per_q)
                    _v_task = _aio.ensure_future(
                        _get_chunk_data(eq, chunks_vdb, text_chunks_db, eq_param)
                    )
                if text_chunks_db is not None and eq:

                    async def _bm25():
                        try:
                            return await text_chunks_db.full_text_search(
                                eq,
                                top_k=_exp_top_k_per_q,
                                document_ids=query_param.document_ids,
                            )
                        except Exception as e:
                            logger.warning(f"[Decomp] BM25 failed for '{eq[:40]}…': {e}")
                            return []

                    _b_task = _aio.ensure_future(_bm25())

                v_res = await _v_task if _v_task else []
                b_res = await _b_task if _b_task else []
                return v_res, b_res

            _exp_tasks = [_expand_one_query(eq) for eq in expansion_queries if eq]
            _exp_results = await _aio.gather(*_exp_tasks, return_exceptions=True)

            _exp_added_v = 0
            _exp_added_b = 0
            _existing_chunk_ids = {
                (c.get("chunk_id") or c.get("source_chunk_id") or c.get("id"))
                for c in (chunk_text_units + bm25_text_units)
                if c
            }
            _existing_chunk_ids.discard(None)

            for r in _exp_results:
                if isinstance(r, Exception):
                    continue
                v_res, b_res = r
                # Merge vector results
                for chunk in v_res or []:
                    cid = chunk.get("chunk_id") or chunk.get("source_chunk_id") or chunk.get("id")
                    if cid and cid not in _existing_chunk_ids:
                        chunk_text_units.append(chunk)
                        _existing_chunk_ids.add(cid)
                        _exp_added_v += 1
                # Merge BM25 results
                for chunk in b_res or []:
                    cid = chunk.get("chunk_id") or chunk.get("doc_id") or chunk.get("id")
                    if cid and cid not in _existing_chunk_ids:
                        bm25_text_units.append(chunk)
                        _existing_chunk_ids.add(cid)
                        _exp_added_b += 1

            if _exp_added_v + _exp_added_b > 0:
                logger.info(
                    f"[Decomp] expansion_queries={len(expansion_queries)}: "
                    f"+{_exp_added_v} vector, +{_exp_added_b} bm25 chunks merged"
                )
        except Exception as e:
            logger.warning(
                f"[Decomp] expansion via sub-queries failed (non-fatal): {type(e).__name__}: {e}"
            )

    # Cross-doc reference expansion (F7): when query contains rare tokens (IDs),
    # find chunks that reference the same token even if they're in different documents.
    ref_expansion_units = []
    if original_query:
        try:
            from pathyderm.retrieval.reference_resolver import get_reference_index

            _ref_idx = get_reference_index()
            _expanded_chunk_ids = _ref_idx.expand_query(original_query, max_expansion=10)
            if _expanded_chunk_ids:
                seen_ids = set()
                for u in chunk_text_units + bm25_text_units:
                    cid = u.get("chunk_id") or u.get("source_chunk_id") or u.get("id")
                    if cid:
                        seen_ids.add(str(cid))
                new_ids = [cid for cid in _expanded_chunk_ids if str(cid) not in seen_ids]
                if new_ids and text_chunks_db is not None:
                    try:
                        for cid in new_ids[:10]:
                            chunk_data = await text_chunks_db.get_by_id(cid)
                            if chunk_data:
                                if isinstance(chunk_data, dict):
                                    ref_expansion_units.append(chunk_data)
                                else:
                                    ref_expansion_units.append(
                                        {"content": str(chunk_data), "chunk_id": cid}
                                    )
                    except Exception as e:
                        logger.warning(f"[RefExpansion] chunk fetch failed: {e}")
                if ref_expansion_units:
                    logger.info(
                        f"[RefExpansion] Expanded {len(ref_expansion_units)} chunks via cross-doc reference"
                    )
        except Exception as e:
            logger.warning(f"[RefExpansion] failed (non-fatal): {e}")

    # Fact Triples Search (Fast-Path Knowledge Graph)
    # Extracts atomic semantic triples before deep processing.
    fact_triples_block = ""
    _ft_enabled = bool(
        (global_config or {}).get("addon_params", {}).get("fact_triples_enabled", False)
    )
    if _ft_enabled and original_query:
        from pathyderm.ingestion.fact_triples import search_fact_triples

        _namespace = getattr(text_chunks_db, "namespace", "")
        _embedding_func = getattr(entities_vdb, "embedding_func", None)
        if _namespace and _embedding_func:
            try:
                _target_k = int(
                    (global_config or {}).get("addon_params", {}).get("fact_triples_top_k", 5)
                )
                _search_k = _target_k
                # Simple fallback to cross-encoder if set
                _rerank_enabled = bool(
                    (global_config or {}).get("addon_params", {}).get("rerank_fact_triples", False)
                )
                _ce_model = (global_config or {}).get("addon_params", {}).get("cross_encoder_model")
                if _rerank_enabled and _ce_model:
                    _search_k = max(15, _target_k * 3)

                facts = await search_fact_triples(
                    query=original_query,
                    namespace=_namespace,
                    embedding_func=_embedding_func,
                    top_k=_search_k,
                    min_score=0.45,
                )

                if facts and _rerank_enabled and _ce_model:
                    try:
                        from pathyderm.retrieval.unified_scorer import (
                            resolve_reranker_params,
                            score_pairs_unified,
                        )

                        texts = [
                            f"{f['subject']} | {f['predicate']} | {f['object']}" for f in facts
                        ]
                        _rk_params = resolve_reranker_params(
                            (global_config or {}).get("addon_params", {}) or {}
                        )
                        ce_scores = await score_pairs_unified(
                            query=original_query,
                            texts=texts,
                            **_rk_params,
                        )
                        if ce_scores and len(ce_scores) == len(facts):
                            scored = sorted(
                                zip(facts, ce_scores, strict=False),
                                key=lambda x: x[1],
                                reverse=True,
                            )
                            facts = [
                                dict(f, _ce_score=round(float(s), 3)) for f, s in scored[:_target_k]
                            ]
                        else:
                            facts = facts[:_target_k]
                    except Exception as e:
                        logger.warning(f"[FactTriplesRerank] failed in context_builder: {e}")
                        facts = facts[:_target_k]
                elif facts:
                    facts = facts[:_target_k]

                if facts:
                    _ft_count = len(facts)
                    _ft_facts = facts  # surface to retrieval_info["debug"]["fact_triples"]
                    lines = ["DIRECT FACTS FOUND (indexed atomic triples):"]
                    for f in facts:
                        _src = f"[source:{f['source_id']}"
                        if f.get("doc_id"):
                            _src += f" doc:{f['doc_id']}"
                        if "_ce_score" in f:
                            _src += f" cos:{f['score']} ce:{f['_ce_score']}]"
                        else:
                            _src += f" score:{f['score']}]"
                        lines.append(
                            f"  • {f['subject']} → {f['predicate']} → {f['object']}  {_src}"
                        )
                    fact_triples_block = "\n".join(lines) + "\n\n"
                    logger.info(f"Fact Triples search found {_ft_count} atomic facts")
            except Exception as e:
                logger.warning(f"Fact Triples search failed (non-fatal): {e}")

    # Combine raw text units for storage and context generation
    graph_units = []
    vector_units = []
    bm25_units = []
    seen_chunks = set()

    # Helper: ensure chunk_id in the object (not only local). Trace showed that
    # graph/vector/bm25 chunks can reach WITHOUT chunk_id (comes from reconstruction
    # of paths), and the small engine used `id(c)` (Python) as fallback —
    # breaking max_per_doc (each anonymous turned into "own doc").
    def _ensure_chunk_id(t: dict) -> str:
        cid = t.get("chunk_id") or t.get("source_chunk_id")
        if not cid:
            cid = compute_mdhash_id(t.get("content", "") or "", prefix="chunk-")
            t["chunk_id"] = cid
        return cid

    # Add high level sources first
    if "hl_text_units_raw" in locals():
        for t in hl_text_units_raw:
            chunk_id = _ensure_chunk_id(t)
            if chunk_id not in seen_chunks:
                graph_units.append(t)
                seen_chunks.add(chunk_id)

    # Add low level sources
    if "ll_text_units_raw" in locals():
        for t in ll_text_units_raw:
            chunk_id = _ensure_chunk_id(t)
            if chunk_id not in seen_chunks:
                graph_units.append(t)
                seen_chunks.add(chunk_id)

    # Add chunk sources (Vector Search Results)
    if chunk_text_units:
        for t in chunk_text_units:
            chunk_id = _ensure_chunk_id(t)
            if chunk_id not in seen_chunks:
                vector_units.append(t)
                seen_chunks.add(chunk_id)

    # Add BM25 sources (Full-Text Search Results)
    if bm25_text_units:
        for t in bm25_text_units:
            chunk_id = _ensure_chunk_id(t)
            if chunk_id not in seen_chunks:
                bm25_units.append(t)
                seen_chunks.add(chunk_id)

    # Add cross-doc reference expansion units
    if ref_expansion_units:
        for t in ref_expansion_units:
            chunk_id = _ensure_chunk_id(t)
            if chunk_id not in seen_chunks:
                bm25_units.append(t)
                seen_chunks.add(chunk_id)

    # Round-Robin 3 fonts (Graph, Vector, BM25) with token truncation.
    # Inspired by LightRAG and the original PathRAG paper (truncate_list_by_token_size).
    #
    # Why NOT use fixed quotas (e.g. 60/40)?
    #   - Graph units are already text chunks found via graph; they compete for the same space.
    #   - Fixed quotas discard good chunks prematurely when a source brings more
    #     relevant results that the quota allows.
    #   - Truncating by tokens respects the actual cost of each chunk (a chunk of
    #     50 tokens do not waste the same "vaga" as one of 500 tokens).
    #
    # Intercalation order: 1 Graph → 1 Vector → 1 BM25 → 1 Graph → ...
    # This ensures diversity of sources without favoring any arbitrarily.
    from pathyderm.lib.utils import truncate_list_by_token_size

    combined_text_units = []
    seen_rr = set()
    max_rr_len = max(len(graph_units), len(vector_units), len(bm25_units), 1)

    for i in range(max_rr_len):
        for source in (graph_units, vector_units, bm25_units):
            if i < len(source):
                chunk = source[i]
                cid = chunk.get("chunk_id") or chunk.get("source_chunk_id")
                if not cid:
                    cid = compute_mdhash_id(chunk.get("content", ""), prefix="chunk-")
                if cid not in seen_rr:
                    combined_text_units.append(chunk)
                    seen_rr.add(cid)
    pre_dedup_count = len(combined_text_units)

    # ── Dedup overlapping chunks from the same document + start_line ──
    # When two chunks share the same (document_id, start_line), they are
    # different slices of the same page. Keeping both confuses the LLM:
    # it assigns different citation IDs to essentially the same location,
    # and may cite the wrong one. We keep the more informative chunk.
    if combined_text_units:
        _dedup_map = {}  # (doc_id, start_line) -> best chunk
        _dedup_order = []  # preserve insertion order
        for chunk in combined_text_units:
            doc_id = (
                chunk.get("document_id")
                or chunk.get("parent_doc_id")
                or chunk.get("meta", {}).get("document_id")
                or chunk.get("meta", {}).get("parent_doc_id")
            )
            sl = chunk.get("start_line") or chunk.get("meta", {}).get("start_line")
            if doc_id is not None and sl is not None:
                dedup_key = (str(doc_id), str(sl))
                existing = _dedup_map.get(dedup_key)
                if existing is None:
                    _dedup_map[dedup_key] = chunk
                    _dedup_order.append(dedup_key)
                else:
                    # Keep the chunk with more content (more informative)
                    existing_len = len(existing.get("content", ""))
                    new_len = len(chunk.get("content", ""))
                    if new_len > existing_len:
                        _dedup_map[dedup_key] = chunk
            else:
                # No doc_id or start_line — can't dedup, keep as-is
                unique_key = ("__no_dedup__", id(chunk))
                _dedup_map[unique_key] = chunk
                _dedup_order.append(unique_key)

        deduped = [_dedup_map[k] for k in _dedup_order if k in _dedup_map]
        if len(deduped) < len(combined_text_units):
            logger.info(
                f"Chunk dedup: removed {len(combined_text_units) - len(deduped)} "
                f"overlapping chunks (same document_id + start_line)"
            )
        combined_text_units = deduped

    pre_truncation_count = len(combined_text_units)

    # Saliency Filter via Cross-Encoder.
    # The model comes from addon_params.cross_encoder_model — set by rag_manager
    # from user_settings.advanced_config.reranker_model. Skipped if:
    #   - cross_encoder_model not set, OR
    #   - rerank_chunks_enabled=False ("Chunk rerank" toggle).
    # Saliency is the main chunk rerank on the classic path.
    _semantic_query = original_query or ll_kewwords or hl_keywrds
    _cross_encoder_model = (global_config or {}).get("addon_params", {}).get("cross_encoder_model")
    _rerank_chunks_enabled = bool(
        (global_config or {}).get("addon_params", {}).get("rerank_chunks_enabled", True)
    )
    # Cap pre-rerank: retrieval_multiplier (6x) generates hundreds of candidates
    # via round-robin to maximize recall, but feeding 134+ pairs into the
    # cross-encoder is O(N) and very slow (~60s).
    # Priority: rerank_pool_k defined by user in UI → fallback top_k * 3.
    _user_pool_k = (global_config or {}).get("addon_params", {}).get("rerank_pool_k")
    if _user_pool_k is not None:
        try:
            _saliency_pool_cap = int(_user_pool_k)
        except (ValueError, TypeError):
            _saliency_pool_cap = (query_param.top_k or 20) * 3
    else:
        _saliency_pool_cap = (query_param.top_k or 20) * 3
    if (
        _saliency_pool_cap > 0
        and combined_text_units
        and len(combined_text_units) > _saliency_pool_cap
    ):
        logger.info(
            f"[Retrieval] Capping pre-rerank pool from {len(combined_text_units)} "
            f"down to {_saliency_pool_cap} (rerank_pool_k={'user' if _user_pool_k is not None else 'auto'})"
        )
        combined_text_units = combined_text_units[:_saliency_pool_cap]

    _rerank_time = 0.0
    if _semantic_query and combined_text_units and _cross_encoder_model and _rerank_chunks_enabled:
        import time as _rerank_time_module

        if on_step:
            await on_step(
                {
                    "id": "semantic_rerank",
                    "title": f"Applying Semantic Rerank to {len(combined_text_units)} excerpts",
                    "status": "in_progress",
                }
            )
        _rerank_t0 = _rerank_time_module.time()
        try:
            import asyncio

            from pathyderm.retrieval.reranker_catalog import get_reranker_info

            _info = get_reranker_info(_cross_encoder_model)
            if _info:
                _kind = _info.kind
            elif str(_cross_encoder_model).startswith("custom:") or "/" not in str(
                _cross_encoder_model
            ):
                # Custom IDs (`custom:<profile>`) or without `/` are not repos HF Hub.
                _kind = "api"
            else:
                _kind = "local"

            _pre_rank_count = len(combined_text_units)
            logger.info(
                f"[SaliencyFilter] Rerank enabled — model: {_cross_encoder_model} (kind={_kind})"
            )
            for chunk in combined_text_units:
                filename = (
                    chunk.get("filename")
                    or chunk.get("source_filename")
                    or chunk.get("meta", {}).get("filename")
                    or ""
                )
                section_path = (
                    chunk.get("section_path") or chunk.get("meta", {}).get("section_path") or ""
                )
                from pathyderm.retrieval.span_classifier import build_rerank_context

                chunk["_rerank_content"] = build_rerank_context(
                    chunk.get("content", ""),
                    filename=filename,
                    section_path=section_path,
                    position_ratio=chunk.get("position_ratio")
                    or (chunk.get("meta", {}) or {}).get("position_ratio", 0.0),
                )

            if _kind == "api":
                # API route: uses score_pairs_unified (DeepInfra Qwen/Nemotron etc).
                from pathyderm.retrieval.unified_scorer import (
                    resolve_reranker_params,
                    score_pairs_unified,
                )

                _texts = [c.get("_rerank_content", "") for c in combined_text_units]
                _rk_params = resolve_reranker_params(
                    (global_config or {}).get("addon_params", {}) or {}
                )
                _scores = await score_pairs_unified(
                    query=_semantic_query,
                    texts=_texts,
                    **_rk_params,
                )
                for c, s in zip(combined_text_units, _scores, strict=False):
                    c["_saliency_score"] = float(s)
            else:
                from pathyderm.retrieval.local_reranker import get_cross_encoder

                reranker = get_cross_encoder(_cross_encoder_model)
                if reranker is None:
                    raise RuntimeError(
                        f"get_cross_encoder returned None for '{_cross_encoder_model}'"
                    )
                # Runs local inference in a thread so it doesn't block the event loop.
                combined_text_units = await asyncio.to_thread(
                    reranker.rerank_dicts,
                    query=_semantic_query,
                    context_list=combined_text_units,
                    content_key="_rerank_content",
                    score_key="_saliency_score",
                )

            # Threshold Culling (surgical cut)
            # mmarco-mMiniLMv2-L12 is calibrated post-sigmoid: <0.10 is typically
            # noise. 0.01 let almost everything through and the token truncator wasted
            # space on irrelevant chunks. 0.10 cuts real noise while preserving
            # the BM25 rescue (which protects exact factual evidence).
            # Override via addon_params.saliency_cutoff (float in [0, 1]).
            # Safety: if the cut would empty the list, keep the pre-cull list.
            cutoff_threshold = float(
                (global_config or {}).get("addon_params", {}).get("saliency_cutoff", 0.10)
            )
            culled_units = [
                c for c in combined_text_units if c.get("_saliency_score", 0) >= cutoff_threshold
            ]

            if len(culled_units) > 0:
                combined_text_units = culled_units

            # Order from most to least relevant
            combined_text_units.sort(key=lambda c: c.get("_saliency_score", 0), reverse=True)

            # Log for diagnosis
            top3 = combined_text_units[:3]
            top3_scores = [
                f"{c.get('chunk_id', '?')[:15]}={c.get('_saliency_score', 0):.3f}" for c in top3
            ]
            logger.info(
                f"[SaliencyFilter] Cross-Encoder Rerank via {_cross_encoder_model}: "
                f"{_pre_rank_count} -> {len(combined_text_units)} chunks "
                f"(Cutoff > {cutoff_threshold}). Top-3: {', '.join(top3_scores)}"
            )
            _rerank_applied = True

            if on_step:
                await on_step({"id": "semantic_rerank", "status": "completed"})

        except Exception as e:
            # A6: instead of falling back to the unordered ORIGINAL list (round-robin
            # merge order), sort by the bi-encoder/BM25 score.
            # Second-best option — preserves some notion of relevance
            # instead of handing the LLM an arbitrary order as if it had been
            # reranked.
            combined_text_units.sort(
                key=lambda c: float(c.get("score", 0.0) or 0.0),
                reverse=True,
            )
            logger.warning(
                f"[SaliencyFilter] Reranker ({_cross_encoder_model}) failed — "
                f"fallback: sorting by original bi-encoder/BM25 score. "
                f"Error: {type(e).__name__}: {e}"
            )
        finally:
            _rerank_time = _rerank_time_module.time() - _rerank_t0
    elif _semantic_query and combined_text_units:
        # Traceability: rerank was skipped because no model was configured.
        # It is not silence: it is an auditable decision (to avoid hidden default).
        logger.info(
            "[SaliencyFilter] Rerank SKIPPED — no cross_encoder_model "
            "configured in advanced_config (audit: no hidden fallback)."
        )

    # ── Structural Score Boost (F8/F10) ──
    # Zero LLM calls. Only rule: structural/meta queries boost structural chunks.
    # Everything else (F2/F3/F5/F12) is handled by the cross-encoder seeing
    # section_path + filename in the rerank context — no discrete labels needed.
    _struct_boost_count = 0
    if _semantic_query and combined_text_units:
        try:
            from pathyderm.retrieval.span_classifier import (
                _is_structural_query,
                compute_structural_boost,
            )

            if _is_structural_query(_semantic_query):
                _struct_boost = 0.12
                for chunk in combined_text_units:
                    meta = chunk.get("meta", {}) if isinstance(chunk.get("meta"), dict) else {}
                    chunk_meta = {
                        "is_structural": chunk.get("is_structural")
                        or meta.get("is_structural", False),
                    }
                    boost = compute_structural_boost(chunk_meta, _semantic_query, _struct_boost)
                    if boost > 0:
                        current_score = chunk.get("_saliency_score", chunk.get("score", 0.0))
                        if isinstance(current_score, (int, float)):
                            chunk["_saliency_score"] = float(current_score) + boost
                            _struct_boost_count += 1
                if _struct_boost_count > 0:
                    combined_text_units.sort(
                        key=lambda c: c.get("_saliency_score", c.get("score", 0.0)), reverse=True
                    )
                    logger.info(f"[StructBoost] boosted {_struct_boost_count} structural chunks")
        except Exception as e:
            logger.warning(f"[StructBoost] failed (non-fatal): {e}")

    # Conservative lexical rescue: keep a few exact BM25 hits visible after the
    # semantic reranker. This protects factual/numeric evidence that lexical
    # search found but the cross-encoder under-ranked, without globally
    # reordering the context by broad lexical coverage.
    if bm25_text_units and combined_text_units:

        def _chunk_id(chunk: dict) -> str:
            cid = chunk.get("chunk_id") or chunk.get("source_chunk_id") or chunk.get("id")
            if cid:
                return str(cid)
            return compute_mdhash_id(chunk.get("content", ""), prefix="chunk-")

        def _chunk_position_key(chunk: dict) -> tuple[str, str] | None:
            meta = chunk.get("meta", {}) if isinstance(chunk.get("meta"), dict) else {}
            doc_id = (
                chunk.get("document_id")
                or chunk.get("parent_doc_id")
                or meta.get("document_id")
                or meta.get("parent_doc_id")
            )
            start_line = chunk.get("start_line") or meta.get("start_line")
            if doc_id is None or start_line is None:
                return None
            return (str(doc_id), str(start_line))

        rescue_sources = {"bm25", "bm25_or", "trigram_fallback"}
        max_rescues = max(1, min(3, (query_param.top_k or 10) // 10 or 1))
        existing_top_ids = {_chunk_id(c) for c in combined_text_units[:8]}
        rescue_candidates = []

        def _lexical_terms(text: str) -> set[str]:
            return {
                token
                for token in _re_module.findall(r"[\wÀ-ÿ]+", (text or "").lower())
                if len(token) >= 4 and not token.isdigit()
            }

        query_terms = _lexical_terms(_semantic_query or "")
        query_identifiers = _re_module.findall(
            r"\d{4,}[-.]\d{2,}[-.\d]*"  # structured document IDs (docket-style, tax IDs, long numbers)
            r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
            r"|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}"
            r"|\d{3}\.\d{3}\.\d{3}-\d{2}"
            r"|\b\d{8,}\b",
            _semantic_query or "",
        )
        bm25_or_max_score = max(
            [
                float(c.get("score", 0.0) or 0.0)
                for c in bm25_text_units
                if c.get("source") == "bm25_or"
            ]
            or [0.0]
        )

        for chunk in bm25_text_units:
            source = chunk.get("source")
            if source not in rescue_sources:
                continue
            cid = _chunk_id(chunk)
            if cid in existing_top_ids:
                continue
            content = chunk.get("content", "") or ""
            if source == "bm25_or":
                score = float(chunk.get("score", 0.0) or 0.0)
                if bm25_or_max_score and score < (bm25_or_max_score * 0.5):
                    continue
                filename = chunk.get("filename") or chunk.get("source_filename") or ""
                searchable_text = f"{filename}\n{content}"
                if query_identifiers and not any(
                    identifier in searchable_text for identifier in query_identifiers
                ):
                    continue
                content_terms = _lexical_terms(searchable_text)
                coverage = len(query_terms & content_terms) / max(len(query_terms), 1)
                if coverage < 0.15:
                    continue
            rescue_candidates.append(chunk)
            if len(rescue_candidates) >= max_rescues:
                break

        if rescue_candidates:
            rescue_ids = {_chunk_id(c) for c in rescue_candidates}
            rescue_position_keys = {_chunk_position_key(c) for c in rescue_candidates}
            rescue_position_keys.discard(None)
            keep_before_rescue = 2 if _rerank_applied else 0
            head = combined_text_units[:keep_before_rescue]
            tail = [
                c
                for c in combined_text_units[keep_before_rescue:]
                if _chunk_id(c) not in rescue_ids
                and _chunk_position_key(c) not in rescue_position_keys
            ]
            combined_text_units = head + rescue_candidates + tail
            _bm25_rescue_count = len(rescue_candidates)
            logger.info(
                f"[BM25Rescue] reserved {_bm25_rescue_count} exact lexical chunks "
                f"before token truncation"
            )

    # Per-document coverage cap — before token truncation.
    # Long or repetitive documents have many high-relevance chunks
    # saturating the post-rerank top-K — typically concentrated
    # in the introduction/challenge sections. Deep sections (summary, topics, attachments,
    # technical data) never reach the final context because they are overshadowed
    # by the chunks closest to the query in the initial part of the doc.
    #
    # Generic fix: limit N chunks per document_id, preserving the
    # rerank score order. Adaptive round-robin. No hardcoding by
    # document type/name.
    #
    # Config: user_settings.advanced_config.max_chunks_per_doc
    #   - None or 0 → disabled (original behavior — default)
    #   - N inte → cap in N chunks by document_id
    # OPT-IN by design: nothing changes until the user activates via advanced_config.
    _max_chunks_per_doc = (global_config or {}).get("addon_params", {}).get("max_chunks_per_doc")
    per_doc_cap_removed = 0
    if _max_chunks_per_doc and _max_chunks_per_doc > 0 and combined_text_units:
        _pdc_counts: dict[str, int] = {}
        _pdc_kept: list[dict] = []
        for _chunk in combined_text_units:
            _doc_id = (
                _chunk.get("document_id")
                or _chunk.get("parent_doc_id")
                or _chunk.get("meta", {}).get("document_id")
                or _chunk.get("meta", {}).get("parent_doc_id")
            )
            if _doc_id is None:
                # Without doc_id → preserves (cannot apply cap)
                _pdc_kept.append(_chunk)
                continue
            _key = str(_doc_id)
            if _pdc_counts.get(_key, 0) < _max_chunks_per_doc:
                _pdc_kept.append(_chunk)
                _pdc_counts[_key] = _pdc_counts.get(_key, 0) + 1
            else:
                per_doc_cap_removed += 1
        if per_doc_cap_removed > 0:
            logger.info(
                f"[PerDocCap] cap={_max_chunks_per_doc} | "
                f"{len(combined_text_units)} → {len(_pdc_kept)} "
                f"(removed {per_doc_cap_removed} chunks from the same doc to make room for other docs)"
            )
            combined_text_units = _pdc_kept

    # ── MMR Entity-Only (Week 3, fix P3) ──
    # Reduces the redundancy of chunks coming from the same source entity.
    # Does NOT penalize the same parent_doc (intra-doc multi-hop needs this —
    # Edzel case: c0 + c2 of the same doc-2629).
    # Opt-in via addon_params.mmr_entity_only_enabled.
    _mmr_entity_only_enabled = bool(
        (global_config or {}).get("addon_params", {}).get("mmr_entity_only_enabled", False)
    )
    if _mmr_entity_only_enabled and combined_text_units:
        try:
            from pathyderm.retrieval.hub_aware import mmr_entity_only

            _mmr_lambda = float(
                (global_config or {}).get("addon_params", {}).get("mmr_lambda", 0.7)
            )
            _mmr_penalty = float(
                (global_config or {}).get("addon_params", {}).get("mmr_same_entity_penalty", 0.20)
            )
            _pre_mmr_count = len(combined_text_units)
            combined_text_units = mmr_entity_only(
                combined_text_units,
                query_embedding=None,
                lambda_=_mmr_lambda,
                same_entity_penalty=_mmr_penalty,
                k=query_param.top_k,
            )
            logger.info(
                f"[MMR-EntityOnly] {_pre_mmr_count} → {len(combined_text_units)} "
                f"chunks (λ={_mmr_lambda}, entity_penalty={_mmr_penalty})"
            )
        except Exception as e:
            logger.warning(f"[MMR-EntityOnly] failed (non-fatal): {type(e).__name__}: {e}")

    pre_token_truncation_count = len(combined_text_units)

    # ── Late Parent/Sibling Expansion (Week 1, fix P4) ──
    # For the top-N chunks already ranked, fetch siblings (c±1) and the whole
    # parent_doc. Re-ranks the expanded pool by similarity to the query.
    # Solves intra-doc fragmentation (e.g. a child chunk with "Edzel Advisor"
    # but without the "22nd Court" header from the previous chunk).
    #
    # Inspired by KohakuRAG (arXiv:2603.07612, Mar/2026) and Anthropic
    # Retrieval Contextual (Set/2024). Do not detect binary orphan —
    # lets the ranking decide, avoiding false positives.
    #
    # Opt-in via addon_params.late_expansion_enabled (default False enquanto
    # in validation). Costs: +1 query SQL get_by_ids; +1 batch embedding
    # for expanded chunks (existing cache reuses embeddings).
    _late_exp_enabled = bool(
        (global_config or {}).get("addon_params", {}).get("late_expansion_enabled", False)
    )
    expansion_added = 0
    if _late_exp_enabled and combined_text_units and text_chunks_db is not None:
        try:
            from pathyderm.retrieval.context_expansion import expand_and_rerank

            _exp_top_n = int(
                (global_config or {}).get("addon_params", {}).get("late_expansion_top_n", 10)
            )
            _exp_window = int(
                (global_config or {})
                .get("addon_params", {})
                .get("late_expansion_sibling_window", 1)
            )
            _include_parent = bool(
                (global_config or {})
                .get("addon_params", {})
                .get("late_expansion_include_parent", True)
            )
            _exp_extra_k = int(
                (global_config or {}).get("addon_params", {}).get("late_expansion_extra_k", 8)
            )
            _final_k_exp = query_param.top_k or 20

            _embedding_func = (
                getattr(chunks_vdb, "embedding_func", None) if chunks_vdb is not None else None
            )

            _pre_exp_count = len(combined_text_units)
            combined_text_units = await expand_and_rerank(
                combined_text_units,
                query=_semantic_query or original_query or "",
                text_chunks_db=text_chunks_db,
                embedding_func=_embedding_func,
                final_k=_final_k_exp,
                expansion_budget_tokens=query_param.max_token_for_text_unit,
                expand_top_n=_exp_top_n,
                sibling_window=_exp_window,
                include_parent=_include_parent,
                expansion_extra_k=_exp_extra_k,
            )
            expansion_added = len(combined_text_units) - _pre_exp_count
        except Exception as e:
            logger.warning(f"[LateExpansion] failed (non-fatal): {type(e).__name__}: {e}")

    # Token truncation (same method as the original PathRAG paper)
    combined_text_units = truncate_list_by_token_size(
        combined_text_units,
        key=lambda x: x.get("content", ""),
        max_token_size=query_param.max_token_for_text_unit,
    )
    post_token_truncation_count = len(combined_text_units)

    # Fallback: If top_k is configured and is smaller than the post-token result,
    # also apply top_k as hard cap (context overflow security).
    pre_topk_cap_count = len(combined_text_units)
    if query_param.top_k and len(combined_text_units) > query_param.top_k:
        combined_text_units = combined_text_units[: query_param.top_k]
    post_topk_cap_count = len(combined_text_units)

    if len(combined_text_units) < pre_truncation_count:
        logger.info(
            f"Round-Robin 3-source fusion: {pre_truncation_count} chunks → "
            f"{len(combined_text_units)} after token truncation "
            f"(max_tokens={query_param.max_token_for_text_unit}, "
            f"graph={len(graph_units)}, vector={len(vector_units)}, bm25={len(bm25_units)})"
        )

    def _chunk_brief(chunk: dict) -> str:
        doc_id = chunk.get("document_id") or chunk.get("parent_doc_id") or chunk.get("id")
        filename = (
            chunk.get("filename")
            or chunk.get("source_filename")
            or chunk.get("meta", {}).get("filename")
            or "?"
        )
        start_line = chunk.get("start_line") or chunk.get("meta", {}).get("start_line") or "?"
        score = chunk.get("_saliency_score", chunk.get("score", ""))
        if isinstance(score, float):
            score = f"{score:.3f}"
        return f"doc={doc_id} ln={start_line} score={score} file={str(filename)[:80]}"

    if combined_text_units:
        logger.info("[FinalChunks] " + " | ".join(_chunk_brief(c) for c in combined_text_units[:8]))

    # Build XML context for text units
    from pathyderm.retrieval.chunk_normalizer import normalize_chunk_for_xml

    text_units_xml_parts = ["<documents>"]
    for i, t in enumerate(combined_text_units, start=start_doc_id):
        t, final_id, filename, page_str, lines_str, content = await normalize_chunk_for_xml(
            t, i, full_docs_db
        )

        xml_entry = f"""  <document id="{final_id}">
    <source>{filename or "Unknown"}</source>
    <page>{page_str}</page>
    <lines>{lines_str}</lines>
    <content>
{content}
    </content>
  </document>"""
        text_units_xml_parts.append(xml_entry)

    text_units_xml_parts.append("</documents>")
    text_units_context = "\n".join(text_units_xml_parts)

    retrieval_info = {
        "graph_found": False,
        "vector_found": False,
        "bm25_found": False,
        "debug": {
            "top_k": query_param.top_k,
            "max_token_for_text_unit": query_param.max_token_for_text_unit,
            "cross_encoder_model": _cross_encoder_model_for_multiplier,
            "retrieval_multiplier": _retrieval_multiplier,
            "requested": {
                "keyword_top_k": _kw_top_k,
                "direct_top_k": _direct_top_k,
                "bm25_top_k": _bm25_top_k,
            },
            "counts": {
                "keyword_vector": len(chunk_text_units),
                "graph_unique": len(graph_units),
                "vector_unique": len(vector_units),
                "bm25_unique": len(bm25_units),
                "round_robin": pre_dedup_count,
                "deduped": pre_truncation_count,
                "pre_rerank": locals().get("_pre_rank_count"),
                "per_doc_cap_removed": per_doc_cap_removed,
                "max_chunks_per_doc": _max_chunks_per_doc,
                "late_expansion_enabled": _late_exp_enabled,
                "late_expansion_added": expansion_added,
                "pre_token_truncation": pre_token_truncation_count,
                "post_token_truncation": post_token_truncation_count,
                "pre_topk_cap": pre_topk_cap_count,
                "final": post_topk_cap_count,
            },
            "bm25_source": _bm25_source,
            "bm25_rescue_count": _bm25_rescue_count,
            "rerank_applied": _rerank_applied,
            "rerank_time": _rerank_time,
            "embedding_api_time": _embedding_api_time,
            "db_search_time": _db_search_time,
            "fact_triples_count": _ft_count,
            "fact_triples": _ft_facts,
            "final_top_chunks": [_chunk_brief(c) for c in combined_text_units[:8]],
        },
    }
    if ("hl_text_units_raw" in locals() and hl_text_units_raw) or (
        "ll_text_units_raw" in locals() and ll_text_units_raw
    ):
        retrieval_info["graph_found"] = True

    if chunk_text_units:
        retrieval_info["vector_found"] = True

    if bm25_units:
        retrieval_info["bm25_found"] = True

    sources_block = text_units_context

    if not hl_entities_context.strip():
        hl_entities_context = "No high-level entities found."
    if not hl_relations_context.strip():
        hl_relations_context = "No high-level relationships found."
    if not ll_entities_context.strip():
        ll_entities_context = "No low-level entities found."
    if not ll_relations_context.strip():
        ll_relations_context = "No low-level relationships found."

    if fact_triples_block:
        sources_block = fact_triples_block + sources_block

    context_str = get_prompt("rag_context_template", global_config).format(
        hl_entities_context=hl_entities_context,
        hl_relations_context=hl_relations_context,
        ll_entities_context=ll_entities_context,
        ll_relations_context=ll_relations_context,
        sources_block=sources_block,
    )

    _cb_t1 = _cb_time.time()
    _cb_elapsed = _cb_t1 - _cb_t0
    # R2: one-line telemetry per query — signals the operator needs to
    # diagnose in production without having to read 50+ interspersed log lines.
    logger.info(
        f"[QuerySummary] {_cb_elapsed:.2f}s | "
        f"graph={len(graph_units)} vector={len(vector_units)} "
        f"bm25={len(bm25_units)}(src={_bm25_source}) "
        f"facts={_ft_count} rerank={_rerank_applied} "
        f"bm25_rescue={_bm25_rescue_count} "
        f"rr={pre_dedup_count} dedup={pre_truncation_count} "
        f"late_exp={expansion_added:+d} "
        f"tok={pre_token_truncation_count}->{post_token_truncation_count} "
        f"topk={pre_topk_cap_count}->{post_topk_cap_count} "
        f"final={len(combined_text_units)} ctx_chars={len(context_str)} "
        f"found={{g:{retrieval_info['graph_found']},v:{retrieval_info['vector_found']},b:{retrieval_info['bm25_found']}}}"
    )

    return (
        context_str,
        combined_text_units,
        retrieval_info,
    )

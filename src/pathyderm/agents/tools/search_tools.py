import logging
import re

from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
    summarize_source_item,
)
from pathyderm.lib.base import QueryParam

from .registry import register_tool
from .utils import _normalize_regex_for_postgres

agent_logger = logging.getLogger("PathRAG_Agent")


@register_tool("pathrag_search")
async def _tool_pathrag_search(
    kwargs, rag_instance, global_config, original_query: str, memory=None
) -> str:
    from pathyderm.retrieval.context_builder import _build_query_context

    sub_query = kwargs.get("query", original_query)
    # User configurable limit in UI (/settings → Engine & Limits)
    max_top_k = global_config.get("retrieval_top_k", 15)
    requested_top_k = kwargs.get("top_k", min(10, max_top_k))
    # The agent may ask for less, but NEVER more than the user's roof
    top_k = max(1, min(requested_top_k, max_top_k))

    # Token budget for textual context injected in response
    _text_budget = global_config.get("max_token_for_text_unit", 4000)
    query_param = QueryParam(
        mode="hybrid",
        top_k=top_k,
        max_token_for_text_unit=_text_budget,
    )

    agent_logger.debug(
        f"[pathrag_search] Executando Context Builder para: '{sub_query}' (top_k={top_k})"
    )

    id_counter = 0
    if memory is not None:
        id_counter = memory.scratchpad.get("_next_doc_id", 0)

    # --- MA-RAG: Query Decomposition ---
    import asyncio

    from pathyderm.retrieval.keyword_extractor import extract_keywords
    from pathyderm.retrieval.query_rewriter import decompose_query_for_retrieval

    _addon = (global_config or {}).get("addon_params", {}) or {}
    _model_override = (global_config or {}).get("keyword_extraction_model") or _addon.get(
        "keyword_extraction_model"
    )
    _examples = (global_config or {}).get("addon_params", {}).get("example_number", "") or ""
    _language = _addon.get("language") or "English"

    # Decompose into max 3 simpler sub-queries if it's complex
    sub_queries = await decompose_query_for_retrieval(sub_query, model_override=_model_override)

    # Extract keywords (ll, hl) in parallel for each subquery. This does the
    # graph retrieval hit the extracted nodes/edges (standardized entities)
    # instead of trying similar vectorial with raw conversational query — that
    # was the old standard `[q, q]` that degraded recall at ~60%.
    # Fallback: If the extraction returns empty (LLM timeout or JSON bad), use
    # the raw sub-query on both channels as degraded mode.
    keyword_tasks = [
        extract_keywords(q, examples=_examples, language=_language, model_override=_model_override)
        for q in sub_queries
    ]
    keyword_results = await asyncio.gather(*keyword_tasks, return_exceptions=True)

    gather_tasks = []
    for q, kw_res in zip(sub_queries, keyword_results):
        # A7: Keyword fallback with distinct channels. Before it was (q, q) —
        # same string in both LL and HL — degraded recall ~60% because LL and
        # HL passavam a fazer a mesma busca. Agora: LL=sub-query (foco local),
        # HL uses original_query for global context. If sub_query equals original_query,
        # (non-MA-RAG), behavior equals the previous one.
        if isinstance(kw_res, Exception):
            agent_logger.warning(
                f"[pathrag_search] Keyword extract failed for '{q[:40]}': {kw_res}. Using raw query."
            )
            ll_kw, hl_kw = q, (original_query or q)
        else:
            ll_kw, hl_kw = kw_res
            if not ll_kw and not hl_kw:
                agent_logger.info(
                    f"[pathrag_search] Empty keywords for '{q[:40]}'; falling back to raw query."
                )
                ll_kw, hl_kw = q, (original_query or q)
        gather_tasks.append(
            _build_query_context(
                [ll_kw, hl_kw],
                knowledge_graph_inst=rag_instance.chunk_entity_relation_graph,
                entities_vdb=rag_instance.entities_vdb,
                relationships_vdb=rag_instance.relationships_vdb,
                text_chunks_db=rag_instance.text_chunks,
                query_param=query_param,
                full_docs_db=rag_instance.full_docs,
                chunks_vdb=rag_instance.chunks_vdb,
                original_query=original_query,
                start_doc_id=id_counter,
                global_config=global_config,
            )
        )

    results = await asyncio.gather(*gather_tasks, return_exceptions=True)

    # Merge context_data across all sub-queries
    context_data = []
    _seen_chunk_ids = set()

    for res in results:
        if isinstance(res, Exception):
            agent_logger.warning(f"[MA-RAG] Falha parcial em sub-query: {res}")
            continue

        # Unpack explicitly
        _, partial_data, _ = res
        if not partial_data:
            continue

        for item in partial_data:
            # Deduplicate by chunk_id or id
            chunk_id = item.get("chunk_id") or item.get("id")
            if chunk_id and chunk_id not in _seen_chunk_ids:
                _seen_chunk_ids.add(chunk_id)
                context_data.append(item)

    # Sort merged results by score descending
    context_data.sort(key=lambda x: float(x.get("score", 0.0) or 0.0), reverse=True)
    # Expand effective top_k slightly since we are combining multiple intents
    max_merged = int(top_k * 1.5)
    context_data = context_data[:max_merged]

    # Ensure citation_id exists correctly (from id or chunk_id) if missing
    for item in context_data:
        if not item.get("citation_id"):
            item["citation_id"] = str(item.get("id") or item.get("chunk_id") or "")

    if not context_data:
        # “BM25 Safety Net: direct fallback when graph+vector returns empty”
        # Prevents the agent from becoming completely blind when searching for semântica/grafo
        # He doesn't return candidates, but there are useful lexical correspondences.
        agent_logger.info("[pathrag_search] Graph+vector vazio. Tentando BM25 fallback...")
        try:
            _ns = (
                getattr(rag_instance.full_docs, "namespace", None)
                if hasattr(rag_instance, "full_docs")
                else None
            )
            if _ns:
                _bm25_result = await _tool_keyword_search({"term": sub_query}, _ns)
                if (
                    _bm25_result
                    and "Nenhum resultado" not in _bm25_result
                    and "Erro" not in _bm25_result
                ):
                    agent_logger.info(
                        f"[pathrag_search] BM25 fallback recuperou resultados ({len(_bm25_result)}c)"
                    )
                    return f"[Busca semântica sem resultados, mas a busca textual (BM25) encontrou matches diretos:]\n\n{_bm25_result}"
        except Exception as _bm25_err:
            agent_logger.warning(f"[pathrag_search] BM25 fallback falhou: {_bm25_err}")

        return "Nenhum resultado encontrado no repositório."

    # Save the full context_data for UI to use post-submission
    if memory is not None:
        if "retrieved_context_data" not in memory.scratchpad:
            memory.scratchpad["retrieved_context_data"] = {}

        # Track valid document IDs for citation resolution
        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []

        id_counter = memory.scratchpad.get("_next_doc_id", 0)

        for item in context_data:
            # Bounce Filter: Avoids context poisoning with long tail vector waste
            # Removed absolute threshold: Cross-Encoder sorting + slice handles relevance safely.

            citation_id = str(item.get("citation_id") or item.get("id"))

            # ── SourceRegistry: SOTA Evidence Pack registration ──
            # Register in typed registry (canonical source-of-truth)
            # Boundary normalization: page_number may be a list (e.g. [1]) from context_builder
            _raw_page = item.get("page_number")
            _norm_page = _raw_page[0] if isinstance(_raw_page, list) else _raw_page
            if _norm_page is not None:
                try:
                    _norm_page = int(_norm_page)
                except (ValueError, TypeError):
                    _norm_page = None
            record = memory.source_registry.add(
                document_id=citation_id,
                full_doc_id=str(item.get("full_doc_id", "")),
                chunk_id=str(item.get("chunk_id", "")),
                filename=item.get("filename") or item.get("entity_name") or "",
                content_preview=str(item.get("content", ""))[:500],
                score=float(item.get("score", 0.0) or 0.0),
                retriever="pathrag_search",
                page=_norm_page,
                parent_doc_id=str(item.get("parent_doc_id", "")) or None,
                # Binding Deterministic: spreading Chunk lines to clipping
                # Priority: top-level > meta dict (with explicit parentheses for Python precedence)
                start_line=(
                    item.get("start_line")
                    or (
                        item.get("meta", {}).get("start_line")
                        if isinstance(item.get("meta"), dict)
                        else None
                    )
                ),
                end_line=(
                    item.get("end_line")
                    or (
                        item.get("meta", {}).get("end_line")
                        if isinstance(item.get("meta"), dict)
                        else None
                    )
                ),
            )
            item["citation_id"] = citation_id
            item["evidence_id"] = record.evidence_id

            # Save start_line/end_line back to the item for frontend to receive via real_context
            if item.get("start_line") is None and record.start_line is not None:
                item["start_line"] = record.start_line
            if item.get("end_line") is None and record.end_line is not None:
                item["end_line"] = record.end_line

            # Backward compat: dual-write to scratchpad dicts
            alias_ids = {
                citation_id,
                str(item.get("id", "")).strip(),
                str(item.get("document_id", "")).strip(),
                str(item.get("parent_doc_id", "")).strip(),
                str(item.get("full_doc_id", "")).strip(),
                str(item.get("original_uuid", "")).strip(),
                str(item.get("chunk_id", "")).strip(),
            }
            # ROOT CAUSE FIX: LLM confuses sequential citation_id (e.g. "29")
            # with doc-prefixed IDs (e.g. "doc-2481"), constructing "doc-29".
            # Pre-register "doc-{citation_id}" so lookup always resolves.
            if citation_id.isdigit():
                alias_ids.add(f"doc-{citation_id}")
            for alias_id in {a for a in alias_ids if a}:
                memory.scratchpad["retrieved_context_data"][alias_id] = item

        # Sync valid_document_ids from registry (canonical source)
        memory.scratchpad["valid_document_ids"] = memory.source_registry.get_valid_ids()
        memory.scratchpad["_next_doc_id"] = id_counter + len(context_data)

        log_citation_event(
            "pathrag_search_registered_context",
            query=sub_query,
            top_k=top_k,
            merged_context_count=len(context_data),
            valid_document_ids=memory.scratchpad.get("valid_document_ids", []),
            sources=[summarize_source_item(item) for item in context_data[:20]],
        )

    # Index Mode (MicroCompact L1)
    # Instead of returning 80K of raw XML or calling a SearchWorker, we return only Metadata+Preview Shorty.
    index_results = []
    has_more_data = False
    for item in context_data[:top_k]:
        # Use evidence_id from SourceRegistry (SOTA integer-only format)
        evidence_id = item.get("evidence_id", item.get("citation_id", item.get("id")))
        content = str(item.get("content", ""))

        # Light Sanitization (80/20): Remove OCR noise and tables without changing line count
        content = re.sub(
            r"</?(table|tbody|tr|td|th|thead|div|span|hr|br)[^>]*>",
            " ",
            content,
            flags=re.IGNORECASE,
        )
        content = re.sub(r"[ \t]+", " ", content)

        # Hybrid Quote: expanded preview to preserve [ln:N] visible to LLM
        preview = content[:2000] + ("..." if len(content) > 2000 else "")
        source_name = item.get("filename") or item.get("entity_name") or "Doc_Desconhecido"
        # Include page when available for positional context
        _item_page = item.get("page_number")
        if isinstance(_item_page, list):
            _item_page = _item_page[0] if _item_page else None
        _page_tag = f", pág:{_item_page}" if _item_page else ""

        # LLM sees [E0] + preview with [ln:N] — you can quote [E0
        index_str = f"- [E{evidence_id}] (Fonte: {source_name}{_page_tag}):\n{preview}"
        index_results.append(index_str)

    if len(context_data) > top_k:
        has_more_data = True

    # --- [Arquitetura 2] Fact-triples fast-path ---
    # When fact_triples is enabled (config solved in rag_manager and
    # propagated via addon_params), indexed atomic triple search BEFORE
    # Traditional "RAPID MAP". Weak LLM first reads the direct triple;
    # traditional pathrag chunks follow as fallback/contexto.
    fact_triples_block = ""
    try:
        _addon = (global_config or {}).get("addon_params", {}) or {}
        _ft_enabled = bool(_addon.get("fact_triples_enabled", False))
        if _ft_enabled:
            from pathyderm.ingestion.fact_triples import search_fact_triples

            _namespace = getattr(rag_instance, "kb_namespace", "") or (
                (global_config or {}).get("kb_namespace", "")
            )
            if _namespace:
                # Call wide first — if the fact-triple rerank is
                # on, we seek more candidates (top_k=15) and leave the
                # cross-encoder select the 5 most relevant. No rerank,
                # maintains the previous behavior (top_k=5, cosine-only).
                _ft_rerank_enabled = bool(_addon.get("rerank_fact_triples", False))
                _ft_ce_model = _addon.get("cross_encoder_model")
                _target_k = int(_addon.get("fact_triples_top_k", 5))
                _search_k = (
                    max(15, _target_k * 3) if (_ft_rerank_enabled and _ft_ce_model) else _target_k
                )

                facts = await search_fact_triples(
                    query=sub_query,
                    namespace=_namespace,
                    embedding_func=rag_instance.embedding_func,
                    top_k=_search_k,
                    min_score=0.45,
                )

                # “Cross-encoder rerank of triples” –
                # Distinguish among triples with bi-encoder score nearby
                # (ex.: "Alan Turing → data_nascimento → 1912-06-23" vs
                # "Alan Turing → profissao → mathematician" for "when was born?").
                if facts and _ft_rerank_enabled:
                    if not _ft_ce_model:
                        agent_logger.info(
                            "[FactTriplesRerank] Toggle ON mas cross_encoder_model "
                            "não configurado — rerank PULADO (sem fallback oculto)."
                        )
                    else:
                        try:
                            from pathyderm.retrieval.unified_scorer import (
                                resolve_reranker_params,
                                score_pairs_unified,
                            )

                            texts = [
                                f"{f['subject']} | {f['predicate']} | {f['object']}" for f in facts
                            ]
                            _rk_params = resolve_reranker_params(_addon)
                            ce_scores = await score_pairs_unified(
                                query=sub_query,
                                texts=texts,
                                **_rk_params,
                            )
                            if ce_scores and len(ce_scores) == len(facts):
                                scored = sorted(
                                    zip(facts, ce_scores),
                                    key=lambda x: x[1],
                                    reverse=True,
                                )
                                facts = []
                                for f, s in scored[:_target_k]:
                                    f = dict(f)
                                    f["_ce_score"] = round(float(s), 3)
                                    facts.append(f)
                                _top_log = ", ".join(
                                    f"{f['subject'][:20]}→{f['predicate'][:15]}"
                                    f"={f['_ce_score']:.3f}"
                                    for f in facts[:3]
                                )
                                agent_logger.info(
                                    f"[FactTriplesRerank] ATIVO via {_ft_ce_model}: "
                                    f"{len(texts)} candidatos → top-{len(facts)}. "
                                    f"Top-3: {_top_log}"
                                )
                            else:
                                agent_logger.info(
                                    f"[FactTriplesRerank] {_ft_ce_model} devolveu "
                                    f"scores inválidos — mantendo ordem cosine."
                                )
                                facts = facts[:_target_k]
                        except Exception as _rr_err:
                            agent_logger.error(
                                f"[FactTriplesRerank] falhou ({_ft_ce_model}) — "
                                f"mantendo ordem cosine original: {_rr_err}"
                            )
                            facts = facts[:_target_k]  # trim candidates without reranking
                elif facts:
                    agent_logger.debug(
                        "[FactTriplesRerank] Desligado "
                        f"(toggle={_ft_rerank_enabled}, "
                        f"model={'set' if _ft_ce_model else 'unset'})"
                    )
                    facts = facts[:_target_k]  # manter comportamento anterior

                if facts:
                    lines = ["FATOS DIRETOS ENCONTRADOS (triplas atômicas indexadas):"]
                    for f in facts:
                        _src = f"[source:{f['source_id']}"
                        if f.get("doc_id"):
                            _src += f" doc:{f['doc_id']}"
                        # Score: if you have _ce_score (reranked), show AMBOS for audit
                        if "_ce_score" in f:
                            _src += f" cos:{f['score']} ce:{f['_ce_score']}]"
                        else:
                            _src += f" score:{f['score']}]"
                        lines.append(
                            f"  • {f['subject']} → {f['predicate']} → {f['object']}  {_src}"
                        )
                    fact_triples_block = "\n".join(lines) + "\n\n"
                    agent_logger.info(
                        f"[FactTriples] {len(facts)} triplas diretas para query "
                        f"'{sub_query[:80]}' (top score: {facts[0].get('_ce_score', facts[0]['score'])})"
                    )
    except Exception as _ft_err:
        agent_logger.debug(f"[FactTriples] fast-path failed (non-fatal): {_ft_err}")

    res_str = (
        fact_triples_block
        + 'MAPA RÁPIDO GERADO COM SUCESSO. Encontramos {count} resultados relevantes.\n\n{list}\n\nINSTRUÇÃO DE CITAÇÃO: Use [E<ID_DO_DOC_NO_CONTEXTO>], etc, [E2]... para citar as fontes acima. O sistema resolve automaticamente.\n\n[ARQUITETO/INVESTIGADOR: Se algum dos trechos acima parecer promissor, DELEGUE a leitura detalhada a um sub-agente via spawn_worker. Exemplo: spawn_worker(task="Leia o doc E0...")]'.format(
            count=len(index_results), list="\n".join(index_results)
        )
    )
    if has_more_data:
        res_str += "\n[Atenção: Há mais resultados ocultos, tente uma busca com outros termos se não achou o que precisava]"

    # Null-result warning: shoots in 2 signals (anyone enough):
    #   (1) First name (capitalised token) of the AUSTHER query of the previews.
    #       First names are semantic pivot — if the query is about "Jacinto"
    #       and no preview mentions "jacinto", the retrieval failed
    #       catastrophically (small models tend to hallucinate response to
    #       from irrelevant data returned).
    #   (2) ≥ half of the content tokens (≥ 5 chars, non-digit) absent.
    # Agnostic heuristic to language: no stopword lists.
    _raw_q = str(sub_query or "")
    _q_lower = _raw_q.lower()
    _preview_lower = "\n".join(index_results).lower() if index_results else ""

    # (1) First names: capital tokens, ≥3 chars
    _proper_nouns = re.findall(r"\b[A-ZÀ-Ý][\wÀ-ÿ]{2,}\b", _raw_q)
    _missing_names = [n for n in _proper_nouns if n.lower() not in _preview_lower]

    # (2) Tokens of content (≥ 5 chars)
    _keywords = [w for w in re.findall(r"\b[\wÀ-ÿ]{5,}\b", _q_lower) if not w.isdigit()]
    _missing_keywords = [k for k in _keywords if k not in _preview_lower]

    _trigger = bool(_missing_names) or (
        _keywords and _missing_keywords and len(_missing_keywords) * 2 >= len(_keywords)
    )

    if _trigger and index_results:
        _hint = _missing_names[0] if _missing_names else _missing_keywords[0]
        _missing_preview = (_missing_names + _missing_keywords)[:3]
        res_str += (
            f"\n\n⚠️ Termos {_missing_preview} não aparecem literalmente nos "
            f"resultados acima. Se você busca por um nome ou termo exato, "
            f'considere `keyword_search(term="{_hint}")` ou '
            f'`grep_search_db(regex_pattern="{_hint}")` antes de concluir.'
        )

    agent_logger.info(
        f"[pathrag_search] Buscou {len(index_results)} docs. Retornando Preview de {len(res_str)} chars (0 inferências LLM!)."
    )
    log_citation_event(
        "pathrag_search_returned_preview",
        query=sub_query,
        preview_count=len(index_results),
        preview_ids=[
            item.get("evidence_id", item.get("citation_id", item.get("id")))
            for item in context_data[:top_k]
        ],
    )
    return res_str


@register_tool("rag_search")
async def _tool_rag_search(
    kwargs, rag_instance, global_config, original_query: str, memory=None
) -> str:
    """Hybrid RAG: Vector similarity + BM25 full-text, fused with RRF."""

    query = kwargs.get("query", original_query)
    # User configurable limit in UI (/settings → Engine & Limits)
    max_top_k = global_config.get("retrieval_top_k", 15)
    requested_top_k = kwargs.get("top_k", min(10, max_top_k))
    top_k = max(1, min(requested_top_k, max_top_k))

    if not query or not query.strip():
        return "Error: query is required."

    agent_logger.info(f"[rag_search] Hybrid search for: '{query[:80]}' (top_k={top_k})")

    # --- Channel 1: Vector similarity search (chunks VDB) ---
    vector_results = []
    if hasattr(rag_instance, "chunks_vdb") and rag_instance.chunks_vdb is not None:
        try:
            from pathyderm.lib.base import QueryParam as _QP

            _vp = _QP(mode="hybrid", top_k=top_k * 3)  # Fetch extra for RRF fusion
            from pathyderm.retrieval.vector_search import _get_chunk_data

            vector_results = await _get_chunk_data(
                query, rag_instance.chunks_vdb, rag_instance.text_chunks, _vp
            )
        except Exception as e:
            agent_logger.warning(f"[rag_search] Vector search error: {e}")

    # --- Channel 2: BM25 full-text search ---
    bm25_results = []
    if hasattr(rag_instance, "text_chunks") and rag_instance.text_chunks is not None:
        try:
            bm25_results = await rag_instance.text_chunks.full_text_search(
                query=query, top_k=top_k * 3
            )
        except Exception as e:
            agent_logger.warning(f"[rag_search] BM25 search error: {e}")

    # --- RRF Fusion (Reciprocal Rank Fusion) ---
    # Score = sum(1 / (k + rank)) across channels. k=60 is standard.
    RRF_K = 60
    rrf_scores: dict[str, float] = {}
    item_map: dict[str, dict] = {}

    def _item_key(item: dict) -> str:
        """Stable dedup key for a chunk result."""
        return str(item.get("id") or item.get("chunk_id") or item.get("doc_id") or id(item))

    # Score vector results
    for rank, item in enumerate(vector_results):
        key = _item_key(item)
        rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
        if key not in item_map:
            item_map[key] = item

    # Score BM25 results
    for rank, item in enumerate(bm25_results):
        key = _item_key(item)
        rrf_scores[key] = rrf_scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
        if key not in item_map:
            item_map[key] = item

    if not rrf_scores:
        # ── Direct SQL BM25 fallback: bypass KV storage layer and query DB directly ──
        agent_logger.info("[rag_search] Both channels empty. Trying direct SQL BM25 fallback...")
        try:
            _ns = (
                getattr(rag_instance.full_docs, "namespace", None)
                if hasattr(rag_instance, "full_docs")
                else None
            )
            if _ns:
                _bm25_result = await _tool_keyword_search({"term": query}, _ns)
                if (
                    _bm25_result
                    and "Nenhum resultado" not in _bm25_result
                    and "Erro" not in _bm25_result
                ):
                    agent_logger.info(
                        f"[rag_search] Direct BM25 fallback recovered results ({len(_bm25_result)}c)"
                    )
                    return f"[Vector+BM25 fusion sem resultados, mas busca textual direta encontrou:]\n\n{_bm25_result}"
        except Exception as _bm25_err:
            agent_logger.warning(f"[rag_search] Direct BM25 fallback failed: {_bm25_err}")

        agent_logger.info("[rag_search] No results from any channel.")
        return "No results found in the repository."

    # Sort by RRF score (higher = better)
    sorted_keys = sorted(rrf_scores.keys(), key=lambda k: rrf_scores[k], reverse=True)
    top_results = sorted_keys[:top_k]

    # --- Track results in memory for citation resolution ---
    id_counter = 0
    if memory is not None:
        id_counter = memory.scratchpad.get("_next_doc_id", 0)
        if "retrieved_context_data" not in memory.scratchpad:
            memory.scratchpad["retrieved_context_data"] = {}
        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []

    # --- Format output as indexed previews ---
    index_results = []
    for idx, key in enumerate(top_results):
        item = item_map[key]
        rrf_score = rrf_scores[key]

        # Removed RRF filter: Maximum RRF scale and ~0.03.

        citation_id = str(
            item.get("id") or item.get("chunk_id") or (id_counter + len(index_results))
        )
        content = str(item.get("content", ""))
        # Hybrid Quote: expanded preview to preserve [ln:N] visible to LLM
        preview = content[:2000] + ("..." if len(content) > 2000 else "")
        source_name = (
            item.get("filename")
            or item.get("source_filename")
            or item.get("entity_name")
            or "Unknown"
        )
        rrf_score = rrf_scores[key]
        # Include page when available
        _rp = item.get("page_number")
        if isinstance(_rp, list):
            _rp = _rp[0] if _rp else None
        _rp_tag = f", pág:{_rp}" if _rp else ""

        # Assign citation ID
        item["citation_id"] = citation_id

        # “SourceRegistry: Evidence Pack registration with chunk lines” –
        if memory is not None:
            record = memory.source_registry.add(
                document_id=citation_id,
                full_doc_id=str(item.get("doc_id", "")),
                chunk_id=str(item.get("chunk_id", "")),
                filename=source_name,
                content_preview=content[:500],
                score=float(rrf_score),
                retriever="search_worker",
                parent_doc_id=str(item.get("parent_doc_id", "")) or None,
                # Deterministic Binding: Spread Chunk Lines
                start_line=(
                    item.get("start_line")
                    or (
                        item.get("meta", {}).get("start_line")
                        if isinstance(item.get("meta"), dict)
                        else None
                    )
                ),
                end_line=(
                    item.get("end_line")
                    or (
                        item.get("meta", {}).get("end_line")
                        if isinstance(item.get("meta"), dict)
                        else None
                    )
                ),
            )
            item["evidence_id"] = record.evidence_id

            # Save start_line/end_line back to item
            if item.get("start_line") is None and record.start_line is not None:
                item["start_line"] = record.start_line
            if item.get("end_line") is None and record.end_line is not None:
                item["end_line"] = record.end_line

            # Backward compat: dual-write to scratchpad dicts
            alias_ids = {
                citation_id,
                str(item.get("id", "")).strip(),
                str(item.get("doc_id", "")).strip(),
                str(item.get("chunk_id", "")).strip(),
                str(item.get("parent_doc_id", "")).strip(),
                str(item.get("document_id", "")).strip(),
            }
            # ROOT CAUSE FIX: same as pathrag_search — pre-register "doc-{N}"
            if citation_id.isdigit():
                alias_ids.add(f"doc-{citation_id}")
            for alias_id in {a for a in alias_ids if a}:
                memory.scratchpad["retrieved_context_data"][alias_id] = item

        # LLM sees [E0] + preview with [ln:N] — you can quote [E0
        index_results.append(
            f"- [E{item.get('evidence_id', citation_id)}] (Source: {source_name}{_rp_tag}, RRF: {rrf_score:.4f}):\n{preview}"
        )

    if memory is not None:
        memory.scratchpad["_next_doc_id"] = id_counter + len(top_results)
        # Sync valid_document_ids from registry (canonical source)
        memory.scratchpad["valid_document_ids"] = memory.source_registry.get_valid_ids()

    # Determine which channels contributed
    vec_count = len(vector_results)
    bm25_count = len(bm25_results)
    channel_info = f"Vector: {vec_count}, BM25: {bm25_count}"

    result_str = (
        f"HYBRID RAG SEARCH RESULTS ({channel_info}). "
        f"Found {len(index_results)} results after RRF fusion.\n\n"
        f"{chr(10).join(index_results)}\n\n"
        f"[NOTE: These results come from pure semantic + lexical matching (no graph). "
        f"Use pathrag_search if you need to explore entity relationships in the knowledge graph.]"
    )

    agent_logger.info(
        f"[rag_search] {len(index_results)} results after RRF fusion "
        f"(vector={vec_count}, bm25={bm25_count}). Output: {len(result_str)} chars."
    )
    return result_str


@register_tool("keyword_search")
async def _tool_keyword_search(kwargs, namespace: str, memory=None) -> str:
    term = kwargs.get("term", "").strip()
    if len(term) < 2:
        return "Erro: O termo precisa ter no mínimo 2 letras."

    log_citation_event(
        "keyword_search_start",
        term=term,
        namespace=namespace,
    )

    # Collect (doc_id, filename, snippet) for scratchpad registration after thread
    _found_docs: list = []

    import asyncio

    def _run_tsquery():
        from sqlalchemy import text

        from pathyderm.db.orm import engine

        try:
            with engine.connect() as conn:
                op = "LIKE" if namespace.endswith("_*") else "="
                ns_val = namespace[:-1] + "%" if namespace.endswith("_*") else namespace

                stmt = text(f"""
                    SELECT id, meta, ts_headline('portuguese', content, websearch_to_tsquery('portuguese', :term), 'StartSel="**", StopSel="**", MaxWords=80, MinWords=40, MaxFragments=2, FragmentDelimiter=" … "') as headline
                    FROM rag_documents 
                    WHERE namespace {op} :ns
                    AND to_tsvector('portuguese', content) @@ websearch_to_tsquery('portuguese', :term)
                    LIMIT 20
                """)
                res = conn.execute(stmt, {"ns": ns_val, "term": term})

                results = []
                # 2-pass dedup: collect parent IDs first, then filter redundant chunks
                all_rows = res.fetchall()
                parent_ids = {
                    str(r._mapping["id"]) for r in all_rows if "::" not in str(r._mapping["id"])
                }
                for row in all_rows:
                    doc_id = row._mapping["id"]
                    # Skip chunks whose parent document is already in the result set
                    if "::" in str(doc_id):
                        parent_id = str(doc_id).split("::")[0]
                        if parent_id in parent_ids:
                            continue
                    meta = row._mapping["meta"]
                    import json

                    if isinstance(meta, str):
                        try:
                            meta = json.loads(meta)
                        except:
                            meta = {}

                    filename = meta.get("filename") or meta.get("doc_id", "Unknown")
                    headline = row._mapping["headline"]
                    snippet = headline.replace("\n", " ").replace("\r", "")

                    results.append(
                        f'- ID: {doc_id} | Documento: {filename}\n  [Trechos Relevantes]: "...{snippet}..."'
                    )
                    # Collect for scratchpad registration (runs outside thread)
                    _found_docs.append(
                        {
                            "doc_id": str(doc_id),
                            "filename": filename,
                            "snippet": snippet[:500],
                            "start_line": meta.get("start_line"),
                            "end_line": meta.get("end_line"),
                            "page_number": meta.get("page_number"),
                        }
                    )

                if not results:
                    # Auto-OR Fallback if the initial query (which uses AND by default because of spaces) fails
                    if (
                        " " in term
                        and " AND " not in term
                        and " OR " not in term
                        and '"' not in term
                    ):
                        fallback_term = term.replace(" ", " OR ")
                        agent_logger.info(
                            f"Auto-refining keyword_search: '{term}' -> '{fallback_term}'"
                        )

                        stmt_fb = text(f"""
                            SELECT id, meta, ts_headline('portuguese', content, websearch_to_tsquery('portuguese', :term), 'StartSel="**", StopSel="**", MaxWords=80, MinWords=40, MaxFragments=2, FragmentDelimiter=" … "') as headline
                            FROM rag_documents 
                            WHERE namespace {op} :ns
                            AND to_tsvector('portuguese', content) @@ websearch_to_tsquery('portuguese', :term)
                            LIMIT 20
                        """)
                        res_fb = conn.execute(stmt_fb, {"ns": ns_val, "term": fallback_term})
                        for row in res_fb.fetchall():
                            d_id = row._mapping["id"]
                            m = row._mapping["meta"]
                            if isinstance(m, str):
                                try:
                                    m = json.loads(m)
                                except:
                                    m = {}
                            f_name = m.get("filename") or m.get("doc_id", "Unknown")
                            head = row._mapping["headline"].replace("\n", " ").replace("\r", "")
                            results.append(
                                f'- ID: {d_id} | Documento: {f_name}\n  [Trechos Relevantes]: "...{head}..."'
                            )
                            _found_docs.append(
                                {
                                    "doc_id": str(d_id),
                                    "filename": f_name,
                                    "snippet": head[:500],
                                    "start_line": m.get("start_line"),
                                    "end_line": m.get("end_line"),
                                    "page_number": m.get("page_number"),
                                }
                            )

                        if results:
                            output = "\n".join(results)
                            log_citation_event(
                                "keyword_search_results",
                                term=term,
                                namespace=namespace,
                                result_count=len(results),
                                previews=results[:10],
                                auto_or=fallback_term,
                            )
                            return f"[Resultados Keyword (Auto-OR Aplicado='{fallback_term}')]\n{output}\n\n[DICA: Use read_chunk_detail para ler a página interira]"

                    # Trigram ILIKE fallback for structured identifiers and hashes.
                    # Only fires when term looks like an identifier and tsvector found nothing.
                    import re as _re

                    _ID_PAT = _re.compile(
                        r"\d{4,}[-.]\d{2,}[-.\d]*"  # structured document IDs (docket-style, tax IDs, long numbers)
                        r"|[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
                        r"|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}"
                        r"|\d{3}\.\d{3}\.\d{3}-\d{2}"
                        r"|\b\d{14}\b|\b\d{11}\b"
                        r"|[0-9a-fA-F]{32,}|\b\d{8,}\b"
                    )
                    _id_matches = _ID_PAT.findall(term)
                    if _id_matches:
                        trgm_token = _id_matches[0]
                        agent_logger.info(f"Trigram ILIKE fallback for identifier: '{trgm_token}'")
                        stmt_trgm = text(f"""
                            SELECT id, meta, content
                            FROM rag_documents
                            WHERE namespace {op} :ns
                            AND content ILIKE :pattern
                            LIMIT 10
                        """)
                        res_trgm = conn.execute(
                            stmt_trgm, {"ns": ns_val, "pattern": f"%{trgm_token}%"}
                        )
                        for row in res_trgm.fetchall():
                            d_id = row._mapping["id"]
                            m = row._mapping["meta"]
                            if isinstance(m, str):
                                try:
                                    m = json.loads(m)
                                except Exception:
                                    m = {}
                            f_name = m.get("filename") or m.get("doc_id", "Unknown")
                            raw = row._mapping["content"] or ""
                            idx_c = raw.lower().find(trgm_token.lower())
                            if idx_c >= 0:
                                s, e = (
                                    max(0, idx_c - 80),
                                    min(len(raw), idx_c + len(trgm_token) + 80),
                                )
                                snippet = raw[s:e]
                            else:
                                snippet = raw[:160]
                            results.append(
                                f'- ID: {d_id} | Documento: {f_name}\n  [Trechos Relevantes]: "...{snippet}..."'
                            )
                        if results:
                            output = "\n".join(results)
                            log_citation_event(
                                "keyword_search_results",
                                term=term,
                                namespace=namespace,
                                result_count=len(results),
                                previews=results[:10],
                                trgm_token=trgm_token,
                            )
                            return f"[Resultados Keyword (Trigram ILIKE='{trgm_token}')]\n{output}\n\n[DICA: Use read_chunk_detail para ler a página inteira]"

                    return f"Nenhum documento encontrado cruzando a expressão booleana '{term}'. DICA: tente usar menos palavras ou ser mais específico."

                output = "\n".join(results)
                log_citation_event(
                    "keyword_search_results",
                    term=term,
                    namespace=namespace,
                    result_count=len(results),
                    previews=results[:10],
                )
                return f"[Resultados Keyword Search (TSVECTOR)]\n{output}\n\n[DICA: Use read_chunk_detail passando o ID para extrair o parágrafo completo]"
        except Exception as e:
            agent_logger.error(f"Erro na Keyword Search: {e!s}", exc_info=True)
            log_citation_event(
                "keyword_search_error",
                level="error",
                term=term,
                namespace=namespace,
                error=str(e),
            )
            return f"Erro no motor TSVECTOR PostgreSQL: {e!s}"

    result = await asyncio.to_thread(_run_tsquery)

    # Register discovered documents in scratchpad for citation resolution
    if memory is not None and _found_docs:
        if "retrieved_context_data" not in memory.scratchpad:
            memory.scratchpad["retrieved_context_data"] = {}
        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []
        for fd in _found_docs:
            did = fd["doc_id"]
            # Skip if already registered (e.g. by read_document or pathrag_search)
            if did in memory.scratchpad["retrieved_context_data"]:
                continue
            # Also register with "doc-" prefix variant
            bare_id = did.replace("doc-", "") if did.startswith("doc-") else did
            prefixed_id = f"doc-{bare_id}" if not did.startswith("doc-") else did
            if prefixed_id in memory.scratchpad["retrieved_context_data"]:
                continue
            item = {
                "id": did,
                "citation_id": did,
                "content": fd["snippet"],
                "filename": fd["filename"],
                "start_line": fd.get("start_line"),
                "end_line": fd.get("end_line"),
                "page_number": fd.get("page_number"),
            }
            memory.scratchpad["retrieved_context_data"][did] = item
            # Register alias (doc-2885 / 2885)
            if prefixed_id != did:
                memory.scratchpad["retrieved_context_data"][prefixed_id] = item
            if did not in memory.scratchpad["valid_document_ids"]:
                memory.scratchpad["valid_document_ids"].append(did)
        agent_logger.debug(
            f"[keyword_search] Registradas {len(_found_docs)} fontes no retrieved_context_data"
        )

    return result


@register_tool("grep_search_db")
async def _tool_grep_search_db(kwargs, namespace: str, memory=None) -> str:
    pattern = kwargs.get("regex_pattern", "").strip()
    mode = kwargs.get("output_mode", "ids_only")
    limit = kwargs.get("limit", 20)

    if not pattern:
        return "Erro: regex_pattern vazio."

    # Standardize Python regex → PostgreSQL POSIX before any execution
    pg_pattern = _normalize_regex_for_postgres(pattern)
    if pg_pattern != pattern:
        agent_logger.debug(f"[grep_search_db] Regex normalizada: '{pattern}' → '{pg_pattern}'")

    import asyncio
    import re

    def _run_grep():
        from sqlalchemy import text

        from pathyderm.db.orm import engine

        try:
            with engine.connect() as conn:
                op = "LIKE" if namespace.endswith("_*") else "="
                ns_val = namespace[:-1] + "%" if namespace.endswith("_*") else namespace

                # “COUNT MODE: Real Count Without LIMIT “
                # Two metrics: (1) how many chunks contain the pattern, (2) how many
                # total substring occurrences exist (via Python on chunks).
                if mode == "count":
                    count_stmt = text(f"""
                        SELECT COUNT(*) as total
                        FROM rag_documents
                        WHERE namespace {op} :ns
                          AND content ~* :pattern
                    """)
                    total_chunks = (
                        conn.execute(count_stmt, {"ns": ns_val, "pattern": pg_pattern}).scalar()
                        or 0
                    )

                    if total_chunks == 0:
                        return f"Nenhum match encontrado no banco para a regex '{pattern}'."

                    # Extract the Regex base term for substring count
                    # Sequence: remove inline flags → escapes from boundary/class → meta-chars
                    base_term = re.sub(r"\(\?[imsxu]\)", "", pattern)
                    base_term = re.sub(r"\\[bBywWdDsS]", "", base_term)  # word boundary, classes
                    base_term = re.sub(r"[\\^$.*+?{}\[\]|()]+", " ", base_term).strip()
                    base_term = base_term.split()[0] if base_term.split() else ""

                    occurrence_info = ""
                    if base_term and len(base_term) >= 2:
                        # Occurrence count via SQL (length trick — performactic)
                        occur_stmt = text(f"""
                            SELECT COALESCE(SUM(
                                (LENGTH(content) - LENGTH(REPLACE(LOWER(content), LOWER(:term), '')))
                                / GREATEST(LENGTH(:term), 1)
                            ), 0) as occurrences
                            FROM rag_documents
                            WHERE namespace {op} :ns
                              AND content ~* :pattern
                        """)
                        total_occurrences = (
                            conn.execute(
                                occur_stmt,
                                {
                                    "ns": ns_val,
                                    "pattern": pg_pattern,
                                    "term": base_term,
                                },
                            ).scalar()
                            or 0
                        )
                        occurrence_info = f" O termo '{base_term}' aparece {int(total_occurrences)} vezes no total (soma de todas as ocorrências dentro dos chunks)."

                    return (
                        f"Contagem exata: {total_chunks} chunks contêm o padrão '{pattern}'."
                        f"{occurrence_info}"
                    )

                # ── SEARCH MODES: ids_only / snippets (com LIMIT) ──
                stmt = text(f"""
                    SELECT id, meta, content 
                    FROM rag_documents 
                    WHERE namespace {op} :ns
                    AND content ~* :pattern
                    LIMIT :limit
                """)
                res = conn.execute(stmt, {"ns": ns_val, "pattern": pg_pattern, "limit": limit})

                rows = res.fetchall()
                if not rows:
                    return f"Nenhum match encontrado no banco para a regex '{pattern}'."

                results = []
                seen_parent_docs = {}  # parent_id -> (filename, match_count)
                for row in rows:
                    doc_id = str(row._mapping["id"])
                    meta = row._mapping["meta"]
                    import json

                    if isinstance(meta, str):
                        try:
                            meta = json.loads(meta)
                        except:
                            meta = {}
                    filename = meta.get("filename") or meta.get("doc_id", "Unknown")
                    content = row._mapping["content"]

                    citation_id = doc_id
                    evidence_id = citation_id
                    if memory is not None and getattr(memory, "source_registry", None):
                        record = memory.source_registry.add(
                            document_id=citation_id,
                            full_doc_id=doc_id.split("::")[0] if "::" in doc_id else doc_id,
                            chunk_id=doc_id,
                            filename=filename,
                            content_preview=content[:500],
                            score=1.0,
                            retriever="grep_search_db",
                            parent_doc_id=doc_id.split("::")[0] if "::" in doc_id else None,
                        )
                        evidence_id = f"E{record.evidence_id}"
                        for alias_id in {citation_id, doc_id, doc_id.split("::")[0], evidence_id}:
                            if alias_id:
                                memory.scratchpad["retrieved_context_data"][alias_id] = {
                                    "id": doc_id,
                                    "filename": filename,
                                    "content": content,
                                    "citation_id": citation_id,
                                    "evidence_id": record.evidence_id,
                                }
                        memory.scratchpad["valid_document_ids"] = (
                            memory.source_registry.get_valid_ids()
                        )

                    if mode == "ids_only":
                        # Deduplicate by parent doc — chunks like doc-123::p1::c0
                        # share the same parent as doc-123
                        parent_id = doc_id.split("::")[0]
                        if parent_id in seen_parent_docs:
                            seen_parent_docs[parent_id] = (
                                seen_parent_docs[parent_id][0],
                                seen_parent_docs[parent_id][1] + 1,
                            )
                        else:
                            seen_parent_docs[parent_id] = (filename, 1)
                    else:
                        try:
                            match = re.search(pattern, content, re.IGNORECASE | re.DOTALL)
                            if match:
                                start = max(0, match.start() - 150)
                                end_cut = min(len(content), match.end() + 150)
                                snippet = content[start:end_cut].replace("\n", " ")
                                results.append(
                                    f'- [{evidence_id}] ID: {doc_id} | Documento: {filename}\n  [Trecho]: "...{snippet}..."'
                                )
                            else:
                                results.append(
                                    f"- [{evidence_id}] ID: {doc_id} | Documento: {filename} (Match em padrão multi-linha opaco)"
                                )
                        except Exception:
                            results.append(
                                f"- [{evidence_id}] ID: {doc_id} | Documento: {filename}"
                            )

                if mode == "ids_only":
                    for pid, (fname, cnt) in seen_parent_docs.items():
                        results.append(f"- ID: {pid} | Documento: {fname} | Menções: {cnt}")

                output = "\n".join(results)
                return f"[Resultados Grep Search ({mode})]\n{output}"

        except Exception as e:
            err_str = str(e)
            agent_logger.error(f"Erro no Regex do Postgres: {err_str}")
            return (
                f"ERRO SINTÁTICO DE REGEX RETORNADO PELO POSTGRESQL.\n"
                f"A sintaxe da expressão '{pattern}' é inválida e estourou um erro: {err_str[:150]}\n\n"
                f"DICA DE AUTOCORREÇÃO: Não tente forçar sintaxe de Regex se você não domina PCRE ou se "
                f"está apenas procurando palavras. Aborte esta ferramenta e chame a `keyword_search` no seu próximo turno, "
                f"ela possui estilo Google, aceita erros sintáticos limpos e operadores lógicos como 'OR' e 'AND'."
            )

    return await asyncio.to_thread(_run_grep)

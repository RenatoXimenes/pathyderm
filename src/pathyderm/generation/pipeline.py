import re as _re

from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
    TextChunkSchema,
)
from pathyderm.lib.prompts import PROMPTS, get_prompt
from pathyderm.lib.utils import (
    CacheData,
    compute_args_hash,
    handle_cache,
    logger,
    save_to_cache,
)
from pathyderm.retrieval.context_builder import _build_query_context


def _is_truncated(response: str) -> bool:
    """Detect if LLM response was truncated mid-generation."""
    if not response or len(response) < 20:
        return False
    stripped = response.rstrip()
    last_50 = stripped[-50:] if len(stripped) > 50 else stripped
    if _re.search(r"\w{2,}$", last_50) and not _re.search(r'[.!?\-:]["\')\]}\s]*$', last_50):
        if stripped.endswith(("...", "…")):
            return False
        if _re.search(
            r"\b(confo|sendo|po|compa|pro|cont|info|rev|reg|proc)\w*$", last_50, _re.IGNORECASE
        ):
            return True
        if stripped[-1] not in '.!?)":\u2026\u2014-':
            return True
    return False


def _build_scope_block(context_data, global_config: dict) -> str:
    """Build a global scope block from retrieved context to prevent LLM scope confusion (F4)."""
    if not context_data:
        return ""
    filenames = set()
    doc_ids = set()
    for chunk in context_data:
        fn = chunk.get("filename") or chunk.get("source_filename") or ""
        if fn:
            filenames.add(fn)
        did = chunk.get("document_id") or chunk.get("parent_doc_id")
        if did:
            doc_ids.add(str(did))
    if not filenames and not doc_ids:
        return ""
    parts = ["All documents below belong to the SAME namespace (same collection/case)."]
    if filenames:
        parts.append(f"Files in scope: {', '.join(sorted(filenames))}.")
    if doc_ids:
        parts.append(f"Document IDs: {', '.join(sorted(doc_ids))}.")
    parts.append(
        "NEVER say that a piece of information is 'in another collection' or 'in another document' if it appears in the documents provided below — everything is in the same scope."
    )
    return "\n".join(parts)


async def kg_query(
    query,
    knowledge_graph_inst: BaseGraphStorage,
    entities_vdb: BaseVectorStorage,
    relationships_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
    global_config: dict,
    hashing_kv: BaseKVStorage = None,
    full_docs_db: BaseKVStorage = None,
    chunks_vdb: BaseVectorStorage = None,
) -> str:
    use_model_func = global_config["llm_model_func"]
    llm_model_name = global_config.get("llm_model_name", "default")
    namespace = hashing_kv.namespace if hashing_kv else "default"
    args_hash = compute_args_hash(namespace, query_param.mode, query, llm_model_name)
    cached_response, quantized, min_val, max_val = await handle_cache(
        hashing_kv, args_hash, query, query_param.mode
    )
    if cached_response is not None:
        return cached_response, [], None

    # Initialize variables that would have been set by handle_cache
    quantized, min_val, max_val = None, None, None

    if query_param.mode not in ["local", "global", "hybrid"]:
        logger.error(f"Unknown mode {query_param.mode} in kg_query")
        return get_prompt("fail_response", global_config), None, None

    # --- Query Rewriting: resolve ambiguous references using conversation history ---
    effective_query = query
    if query_param.history_messages:
        try:
            from .query_rewriter import rewrite_query_for_retrieval

            rewritten = await rewrite_query_for_retrieval(
                query=query,
                history_messages=query_param.history_messages,
                llm_func=use_model_func,
                global_config=global_config,
            )
            if rewritten and rewritten != query:
                effective_query = rewritten
                logger.info(f"Pipeline query rewritten: '{query}' → '{rewritten}'")
        except Exception as e:
            logger.warning(f"Query rewriting failed (non-fatal): {e}")

    # Keyword extraction via shared helper (also used by
    # agent tool _tool_pathrag_search). Preserves all features of fork:
    # Dedicated keyword_extraction_model, Reasoning Model Handling,
    # customizable prompts, expanded provider_urls.
    # [User Modified] Bypassing keyword extraction to use the entire question directly.
    # from pathyderm.engine.query.keyword_extractor import extract_keywords
    # ll_str, hl_str = await extract_keywords(effective_query, global_config)
    ll_str, hl_str = "", ""

    # Fallback: If both empty, skip the retrieval and enter general chat
    # But since we deliberately force the empty keywords to use the question, we don't fallback.
    should_fallback = False
    if should_fallback:
        logger.info("No keywords extracted. Triggering fallback.")

    context = None
    context_data = None
    retrieval_info = None

    # ── Query Decomposition (Week 2, multi-hop) ──
    # Heuristic detector (free) decides if the question is multi-hop.
    # If yes and the opt-in flag is on, +1 LLM call decomposes into sub-questions.
    # Sub-questions become expansion_queries for _build_query_context
    # — only extra vector + BM25 (without replicating the heavy graph/reranker).
    expansion_queries: list[str] = []
    decomposition_report: dict = {}
    _enable_decomp = bool(
        (global_config or {}).get("addon_params", {}).get("enable_query_decomposition", False)
    )
    if _enable_decomp:
        try:
            from pathyderm.retrieval.query_decomposition import (
                decompose_query,
                detect_multihop,
            )

            _is_multi, _multi_signals = detect_multihop(query)
            decomposition_report["multihop_signals"] = _multi_signals
            if _is_multi:
                _max_subq = int(
                    (global_config or {}).get("addon_params", {}).get("decomp_max_sub_questions", 3)
                )
                _sub_qs = await decompose_query(query, use_model_func, max_sub_questions=_max_subq)
                # Drop sub-Qs identical to the original; keep only the additional ones
                _q_norm = query.strip().lower()
                expansion_queries = [sq for sq in _sub_qs if sq.strip().lower() != _q_norm]
                decomposition_report["sub_questions"] = _sub_qs
                decomposition_report["expansion_queries"] = expansion_queries
                if expansion_queries:
                    logger.info(
                        f"[QueryDecomp] multi-hop detected; "
                        f"decomposed into {len(_sub_qs)} sub-queries "
                        f"({len(expansion_queries)} added as expansion)"
                    )
            else:
                decomposition_report["sub_questions"] = [query]
        except Exception as e:
            logger.warning(f"[QueryDecomp] failed (non-fatal): {type(e).__name__}: {e}")
            decomposition_report["error"] = str(e)

    if not should_fallback:
        keywords = [ll_str, hl_str]
        context, context_data, retrieval_info = await _build_query_context(
            keywords,
            knowledge_graph_inst,
            entities_vdb,
            relationships_vdb,
            text_chunks_db,
            query_param,
            full_docs_db,
            chunks_vdb,
            original_query=query,
            global_config=global_config,
            expansion_queries=expansion_queries if expansion_queries else None,
        )
        if retrieval_info is not None and decomposition_report:
            retrieval_info["decomposition"] = decomposition_report

    if query_param.only_need_context:
        return context, context_data, retrieval_info

    usr_prompts = global_config.get("system_prompts", {})

    # If context is None or empty, use general chat fallback
    if context is None:
        logger.info("No context found. Using general chat fallback.")
        sys_prompt = usr_prompts.get("general_chat_response") or PROMPTS["general_chat_response"]
        # Clear context data for fallback to avoid confusion
        context_data = []
        retrieval_info = {"fallback": True, "context": "No context retrieved."}
    elif query_param.system_prompt:
        if "{context_data}" in query_param.system_prompt:
            sys_prompt = query_param.system_prompt.format(context_data=context)
        else:
            sys_prompt = f"{query_param.system_prompt}\n\n{context}"
    else:
        # Synthesis v2: opt-in prompt that allows auditable composite synthesis
        # with format [N:"span"]. Validated post-LLM via citation_resolver.
        _use_synthesis_v2 = bool(
            (global_config or {}).get("addon_params", {}).get("use_synthesis_v2", False)
        )
        if _use_synthesis_v2:
            sys_prompt_temp = (
                usr_prompts.get("rag_response_synthesis_v2") or PROMPTS["rag_response_synthesis_v2"]
            )
        else:
            sys_prompt_temp = usr_prompts.get("rag_response") or PROMPTS["rag_response"]
        scope_block = _build_scope_block(context_data, global_config)
        try:
            sys_prompt = sys_prompt_temp.format(
                context_data=context,
                response_type=query_param.response_type,
                scope_block=scope_block,
            )
        except KeyError:
            # synthesis_v2 does not use response_type; format() would fail since the
            # template only has {context_data} and {scope_block}.
            sys_prompt = sys_prompt_temp.format(
                context_data=context,
                scope_block=scope_block,
            )

    if query_param.only_need_prompt:
        return sys_prompt, context_data, retrieval_info

    # Add prompt details to retrieval_info for frontend debugging
    if retrieval_info is None:
        retrieval_info = {}

    retrieval_info["system_prompt"] = sys_prompt
    retrieval_info["user_query"] = query
    retrieval_info["history_messages"] = query_param.history_messages
    retrieval_info["context"] = context if context else "No context retrieved."

    response = await use_model_func(
        query,
        system_prompt=sys_prompt,
        stream=query_param.stream,
        history_messages=query_param.history_messages,
    )

    # Truncation guard (F9): if response is truncated, retry with explicit continuation
    if isinstance(response, str) and _is_truncated(response) and not query_param.stream:
        logger.warning(
            f"[TruncationGuard] Response appears truncated (ends: ...{response[-40:]}). "
            f"Retrying with continuation prompt."
        )
        continuation_prompt = (
            f"Your previous answer was cut off. CONTINUE EXACTLY from where you stopped, "
            f"without repeating what you already said. Last words of the previous answer: "
            f'"{response[-80:]}"\n\nContinue:'
        )
        continuation = await use_model_func(
            continuation_prompt,
            system_prompt=sys_prompt,
            stream=False,
            history_messages=[{"role": "assistant", "content": response}],
        )
        if isinstance(continuation, str) and continuation.strip():
            response = response + " " + continuation.strip()
            logger.info("[TruncationGuard] Continuation appended successfully.")

    # ── Citation Span Matching (Week 1, fix P6) ──
    # When rag_response_synthesis_v2 is active, the LLM generates [N:"span"].
    # The resolver validates (fuzzy 90%) that the span is in chunk N and converts
    # it to [id_doc:X|pag:P|ln:L] (ref: textual_id_if_any).
    # If the span doesn't match, it still emits a valid citation and logs an issue.
    #
    # context_data is the list of chunks that went to the LLM in the same order
    # as the XML <documents>. 1-based indexing in the prompt.
    if (
        isinstance(response, str)
        and bool((global_config or {}).get("addon_params", {}).get("use_synthesis_v2", False))
        and context_data
    ):
        try:
            from pathyderm.generation.citation_resolver import resolve_citations

            _fuzzy_threshold = float(
                (global_config or {}).get("addon_params", {}).get("citation_fuzzy_threshold", 0.9)
            )
            resolved_response, citation_report = resolve_citations(
                response,
                chunks=context_data,
                fuzzy_threshold=_fuzzy_threshold,
            )
            response = resolved_response
            if retrieval_info is None:
                retrieval_info = {}
            retrieval_info["citation_report"] = citation_report
        except Exception as e:
            logger.warning(f"[CitationResolver] failed (non-fatal): {type(e).__name__}: {e}")

    # Clean response if it echoes system prompt (sanity check)
    if isinstance(response, str) and len(response) > len(sys_prompt) and sys_prompt in response:
        # Removes only identifiable structural snippets (prompt/query/tags).
        # DO NOT strip generic words like "user"/"model" — this corrupts
        # legitimate answers that contained those words.
        response = (
            response.replace(sys_prompt, "")
            .replace(query, "")
            .replace("<system>", "")
            .replace("</system>", "")
            .strip()
        )

    retrieval_info["system_prompt_original"] = query_param.system_prompt

    await save_to_cache(
        hashing_kv,
        CacheData(
            args_hash=args_hash,
            content=response,
            prompt=query,
            quantized=quantized,
            min_val=min_val,
            max_val=max_val,
            mode=query_param.mode,
        ),
    )
    return response, context_data, retrieval_info

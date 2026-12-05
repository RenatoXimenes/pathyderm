import asyncio
import json
import time

from pathyderm.agents.utils import (
    _extract_document_ids,
)
from pathyderm.lib.utils import logger as agent_logger


async def run_and_format_tool(
    tc_inner,
    t_name_inner,
    t_args_inner,
    # --- Injetados ---
    global_config: dict = None,
    memory=None,
    rag_instance=None,
    namespace: str = "",
    _prof_start=None,
    _prof_end=None,
    _friendly=None,
    _event_bus=None,
    iteration: int = 0,
    query: str = "",
    _resolve_worker_config=None,
    fast_model_func=None,
    _build_completion_args=None,
    worker_stream_cb=None,
    run_worker_agent=None,
    max_iterations: int = 4,
    client=None,
    _get_search_worker_model=None,
):
    _sp_tool = _prof_start(
        f"Tool: {_friendly(t_name_inner)}",
        "Orquestrador",
        t_name_inner,
        json.dumps(t_args_inner, ensure_ascii=False)[:200],
    )
    _sp_tool["input_full"] = json.dumps(t_args_inner, ensure_ascii=False)[:1000]

    # --- EVENT BUS: pre_tool_use (Claude Code Hook pattern) ---
    if _event_bus:
        _event_bus.emit(
            "pre_tool_use",
            {
                "tool_name": t_name_inner,
                "args": {k: str(v)[:200] for k, v in t_args_inner.items()},
                "iteration": iteration,
            },
        )

    _tool_exec_start = time.time()

    if t_name_inner == "spawn_worker":
        # ── FLUSH SCRATCHPAD (Memory Contamination Fix) ──
        # Mandatory memory reset step to prevent residual facts from previous
        # iterations (or Auto-Memory) from misleading the sub-agent and the subsequent synthesis.
        if memory and "discovered_facts" in memory.scratchpad:
            memory.scratchpad["discovered_facts"].clear()

        # ── Auto-inject document_ids from SourceRegistry ──
        # When the LLM forgets to pass document_ids, the worker starts
        # blind and wastes iterations. Auto-inject all known IDs from
        # the registry so the prefetch mechanism always works.
        _worker_doc_ids = t_args_inner.get("document_ids")
        if not _worker_doc_ids and memory and memory.source_registry:
            _auto_ids = list(set(r.document_id for r in memory.source_registry if r.document_id))[
                :10
            ]  # Cap at 10 to prevent context overflow
            if _auto_ids:
                _worker_doc_ids = _auto_ids
                agent_logger.info(
                    f"[spawn_worker] Auto-inject {len(_auto_ids)} document_ids "
                    f"from SourceRegistry (LLM não enviou): {_auto_ids}"
                )

        _role = t_args_inner.get("role", "extractor")
        _prompt = t_args_inner.get("prompt", t_args_inner.get("task", ""))
        _tools_allowed = t_args_inner.get("tools_allowed", [])
        _llm_requested_iter = t_args_inner.get("max_iterations", 4)
        # Cap worker iterations to user's global max_iterations setting
        _max_iter = min(_llm_requested_iter, max_iterations)
        _map_reduce = t_args_inner.get("map_reduce_mode", False)

        if _map_reduce and _worker_doc_ids and len(_worker_doc_ids) > 1:
            # ── PREFETCH → retrieved_context_data bridge ──
            # Docs sent to workers via prefetch bypass tool registration.
            # Register them in the orchestrator's retrieved_context_data
            # so the real_context emission includes them in the sidebar.
            if memory and _worker_doc_ids:
                if "retrieved_context_data" not in memory.scratchpad:
                    memory.scratchpad["retrieved_context_data"] = {}
                for _pf_did in _worker_doc_ids:
                    _pf_did_str = str(_pf_did)
                    _pf_content = ""
                    _pf_fname = None

                    if memory.source_registry:
                        for _sr in memory.source_registry:
                            if str(_sr.document_id) == _pf_did_str:
                                _pf_fname = _sr.filename
                                _pf_content = _sr.content_preview
                                break

                    if not _pf_content:
                        try:
                            from sqlalchemy import text

                            from pathyderm.db.orm import engine as _db_engine

                            with _db_engine.connect() as conn:
                                _did_int = int(_pf_did) if str(_pf_did).isdigit() else -1
                                _res = conn.execute(
                                    text(
                                        "SELECT content, meta FROM rag_documents WHERE id = :did OR id = :did_int"
                                    ),
                                    {"did": _pf_did_str, "did_int": _did_int},
                                ).fetchone()
                                if _res:
                                    _pf_content = (_res._mapping["content"] or "")[:2000]
                                    _m = _res._mapping.get("meta", {})
                                    if isinstance(_m, str):
                                        try:
                                            _m = json.loads(_m)
                                        except:
                                            _m = {}
                                    if isinstance(_m, dict) and "filename" in _m:
                                        _pf_fname = _m["filename"]
                        except Exception:
                            pass

                    if _pf_did_str not in memory.scratchpad["retrieved_context_data"]:
                        memory.scratchpad["retrieved_context_data"][_pf_did_str] = {
                            "id": _pf_did_str,
                            "citation_id": _pf_did_str,
                            "content": _pf_content,
                            "filename": _pf_fname or f"Documento {_pf_did_str}",
                            "start_line": 1,
                            "end_line": 1,
                        }
                    if memory.source_registry:
                        # Register in the Pydantic registry model to enable RAGFlow Injection Fix Quote
                        memory.source_registry.add(
                            document_id=_pf_did_str,
                            filename=_pf_fname or f"Documento {_pf_did_str}",
                            content_preview=_pf_content[:500],
                            retriever="prefetch_bridge",
                        )
                agent_logger.info(
                    f"[Prefetch→Context] {len(_worker_doc_ids)} docs registrados "
                    f"no retrieved_context_data e no source_registry do orquestrador"
                )
            _max_concurrent = global_config.get("concurrent_requests_llm")
            if _max_concurrent is None:
                _max_concurrent = 8
            try:
                _max_concurrent = max(1, int(_max_concurrent))
            except (ValueError, TypeError):
                _max_concurrent = 8

            agent_logger.info(
                f"[spawn_worker] Map-Reduce ativado para {len(_worker_doc_ids)} documentos (Concurrency limit: {_max_concurrent})."
            )

            _map_reduce_sem = asyncio.Semaphore(_max_concurrent)

            async def _mp_worker(doc_id):
                async with _map_reduce_sem:
                    # INJECTION FIX (Claude Code XML Gating):
                    # Obliterate the orchestrator's multi-document confusion.
                    # Force the LLM to process ONLY its assigned document ID.
                    from pathyderm.lib.prompts import SYSTEM_PROMPTS_REGISTRY

                    user_prompts = global_config.get("system_prompts", {})
                    router_prompt_raw = user_prompts.get(
                        "WORKER_FORKED_ROUTER"
                    ) or SYSTEM_PROMPTS_REGISTRY.get("WORKER_FORKED_ROUTER", "")

                    isolated_prompt = router_prompt_raw.format(
                        doc_id=doc_id, prompt_original=_prompt
                    )
                    res = await run_worker_agent(
                        task=isolated_prompt,
                        allowed_tools=_tools_allowed,
                        max_iterations=_max_iter,
                        stream_callback=worker_stream_cb,
                        role=_role,
                        prefetch_doc_ids=[doc_id],
                        recursion_depth=1,
                        global_config=global_config,
                        memory=memory,
                        rag_instance=rag_instance,
                        namespace=namespace,
                        _resolve_worker_config=_resolve_worker_config,
                        fast_model_func=fast_model_func,
                        _prof_start=_prof_start,
                        _prof_end=_prof_end,
                        _build_completion_args=_build_completion_args,
                        query=query,
                    )
                    import re as _regex

                    # Translate Worker's internal quotes for native Orchestrator quotes
                    res_translated = _regex.sub(
                        r"\[E\d+(?:[^\]]*)?\]", f"[id_doc:{doc_id}]", str(res)
                    )
                    return f"<!-- DOC {doc_id} -->\n{res_translated.strip()}"

            _mp_tasks = [_mp_worker(doc_id) for doc_id in _worker_doc_ids]
            _mp_results = await asyncio.gather(*_mp_tasks, return_exceptions=True)

            _valid_res = []
            for r in _mp_results:
                if isinstance(r, Exception):
                    _valid_res.append(f"WORKER_FALHOU: Erro na execução: {r!s}")
                else:
                    if len(str(r)) < 50:
                        _valid_res.append(
                            f"WORKER_FALHOU: resultado insuficiente ({len(str(r))} chars)."
                        )
                    else:
                        _valid_res.append(str(r))

            compacted_res = "\n".join(_valid_res)
        else:
            # Layer 2: Normal Iterative Worker (Consolidated)
            agent_logger.info(
                f"[spawn_worker] Modo Consolidado (NotebookLM) para {len(_worker_doc_ids or [])} documentos."
            )
            # ── PREFETCH → retrieved_context_data bridge (Consolidated) ──
            if memory and _worker_doc_ids:
                if "retrieved_context_data" not in memory.scratchpad:
                    memory.scratchpad["retrieved_context_data"] = {}
                for _pf_did in _worker_doc_ids:
                    _pf_did_str = str(_pf_did)
                    _pf_fname = None
                    if memory.source_registry:
                        for _sr in memory.source_registry:
                            if str(_sr.document_id) == _pf_did_str:
                                _pf_fname = _sr.filename
                                break
                    if _pf_did_str not in memory.scratchpad["retrieved_context_data"]:
                        memory.scratchpad["retrieved_context_data"][_pf_did_str] = {
                            "id": _pf_did_str,
                            "citation_id": _pf_did_str,
                            "content": "",
                            "filename": _pf_fname or f"Documento {_pf_did_str}",
                            "start_line": 1,
                            "end_line": 1,
                        }
                    if memory.source_registry:
                        memory.source_registry.add(
                            document_id=_pf_did_str,
                            filename=_pf_fname or f"Documento {_pf_did_str}",
                            retriever="prefetch_bridge",
                        )
            compacted_res = await run_worker_agent(
                task=_prompt,
                allowed_tools=_tools_allowed,
                max_iterations=_max_iter,
                stream_callback=worker_stream_cb,
                role=_role,
                prefetch_doc_ids=_worker_doc_ids,
                recursion_depth=1,
                global_config=global_config,
                memory=memory,
                rag_instance=rag_instance,
                namespace=namespace,
                _resolve_worker_config=_resolve_worker_config,
                fast_model_func=fast_model_func,
                _prof_start=_prof_start,
                _prof_end=_prof_end,
                _build_completion_args=_build_completion_args,
                query=query,
            )
            # Claude Code pattern: discard tiny worker results as failures
            if len(str(compacted_res)) < 50:
                agent_logger.warning(
                    f"[Worker] Resultado muito curto ({len(str(compacted_res))}c) — descartando como falha"
                )
                compacted_res = f"WORKER_FALHOU: resultado insuficiente ({len(str(compacted_res))} chars). Tente outra abordagem."
        raw_res = compacted_res
    else:
        from pathyderm.agents.agent_tools import execute_tool

        raw_res = await execute_tool(
            t_name_inner,
            t_args_inner,
            rag_instance,
            global_config,
            namespace,
            original_query=query,
            memory=memory,
            client=client,
            build_completion_args=_build_completion_args,
            worker_model=_get_search_worker_model(),
        )

        if t_name_inner in [
            "pathrag_search",
            "rag_search",
            "read_document",
            "read_chunk_detail",
        ]:
            # Fix Quote: XML and Previews pass Direct to LLM without extra restrictive compression
            compacted_res = memory.micro_compact(t_name_inner, raw_res)
            agent_logger.info(
                f"Resposta estruturada de '{t_name_inner}' preservada ({len(str(raw_res))} → {len(compacted_res)} chars)"
            )
        else:
            compacted_res = memory.micro_compact(t_name_inner, raw_res)

    _tool_exec_duration = time.time() - _tool_exec_start

    # --- EVENT BUS: post_tool_use (Claude Code Hook pattern) ---
    if _event_bus:
        _event_bus.emit(
            "post_tool_use",
            {
                "tool_name": t_name_inner,
                "duration_s": round(_tool_exec_duration, 3),
                "output_size": len(str(compacted_res)),
                "iteration": iteration,
            },
        )

    # --- TELEMETRY: Registra tool call ---
    try:
        from pathyderm.observability.otel import record_tool_call

        record_tool_call(t_name_inner, namespace)
    except Exception:
        pass

    agent_logger.debug(
        f"Resultado computado de '{t_name_inner}': Tamanho original={len(str(raw_res))} | Compactado={len(compacted_res)} | Duração={_tool_exec_duration:.2f}s"
    )
    _prof_end(
        _sp_tool,
        f"raw={len(str(raw_res))}c, compacted={len(compacted_res)}c | preview: {compacted_res[:250]}...",
    )
    _sp_tool["output_full"] = compacted_res[:1000]

    # Canonical ID extraction (boundary normalization)
    if "valid_document_ids" not in memory.scratchpad:
        memory.scratchpad["valid_document_ids"] = []
    # Extract from both raw and compacted to catch all ID formats
    _combined_text = str(raw_res) + "\n" + str(compacted_res)
    for fid in _extract_document_ids(_combined_text):
        if fid not in memory.scratchpad["valid_document_ids"]:
            memory.scratchpad["valid_document_ids"].append(fid)

    return tc_inner, t_name_inner, compacted_res

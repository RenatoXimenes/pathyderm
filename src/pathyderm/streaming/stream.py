# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
import asyncio
import json
import re
import time
import urllib.request
from typing import cast

from pathyderm.generation.pipeline import _build_scope_block
from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
    TextChunkSchema,
)
from pathyderm.lib.prompts import PROMPTS
from pathyderm.lib.utils import logger
from pathyderm.llm import (
    deepseek_complete_stream,
    gemini_complete_stream,
    openai_complete_stream,
)
from pathyderm.retrieval.context_builder import _build_query_context


def _as_event(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


async def _post_compression(endpoint: str, prompt: str | list[str], ratio: float) -> dict:
    payload = json.dumps({"prompt": prompt, "rate": ratio}).encode("utf-8")

    def _post() -> dict:
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=45) as response:
            return json.loads(response.read().decode("utf-8"))

    return await asyncio.to_thread(_post)


async def _compress_preserving_line_markers(
    text: str, endpoint: str, ratio: float
) -> tuple[str, dict]:
    lines = text.splitlines(keepends=True)
    candidates: list[str] = []
    candidate_indexes: list[int] = []
    prefixes: dict[int, str] = {}
    suffixes: dict[int, str] = {}

    for idx, line in enumerate(lines):
        newline = "\n" if line.endswith("\n") else ""
        body = line[:-1] if newline else line
        if not body.strip():
            continue
        if body.lstrip().startswith(("<documents", "</documents", "<document", "</document")):
            continue
        match = re.match(r"^(\s*\[ln:\d+\]\s*)(.*)$", body)
        if not match:
            continue
        content = match.group(2)
        if len(content.strip()) < 24:
            continue
        prefixes[idx] = match.group(1)
        suffixes[idx] = newline
        candidate_indexes.append(idx)
        candidates.append(content)

    if not candidates:
        return text, {
            "enabled": False,
            "skipped": True,
            "reason": "no_compressible_line_bodies",
            "structured_preserved": True,
        }

    semaphore = asyncio.Semaphore(8)

    async def _compress_one(candidate: str) -> tuple[str, dict]:
        async with semaphore:
            data = await _post_compression(endpoint, candidate, ratio)
        compressed = str(
            data.get("compressed_prompt") or data.get("compressed_text") or candidate
        ).strip()
        return compressed or candidate, data

    compressed_results = await asyncio.gather(
        *(_compress_one(candidate) for candidate in candidates)
    )

    next_lines = list(lines)
    for idx, (compressed, _data) in zip(candidate_indexes, compressed_results):
        next_lines[idx] = f"{prefixes[idx]}{str(compressed).strip()}{suffixes[idx]}"

    compressed_text = "".join(next_lines)
    origin_tokens = sum(
        (data.get("origin_tokens") or 0) for _compressed, data in compressed_results
    )
    compressed_tokens = sum(
        (data.get("compressed_tokens") or 0) for _compressed, data in compressed_results
    )
    return compressed_text, {
        "enabled": True,
        "endpoint": endpoint,
        "structured_preserved": True,
        "compressed_line_count": len(candidates),
        "original_chars": len(text),
        "compressed_chars": len(compressed_text),
        "origin_tokens": origin_tokens,
        "compressed_tokens": compressed_tokens,
        "ratio": round(origin_tokens / compressed_tokens, 2) if compressed_tokens else None,
        "rate": round((compressed_tokens / origin_tokens) * 100, 1) if origin_tokens else None,
    }


async def _compress_context_for_llm(
    texts: str | list[str],
    endpoint: str,
    ratio: float,
) -> tuple[str | list[str], dict]:
    is_list = isinstance(texts, list)
    original_texts = texts if is_list else [texts]
    if not endpoint or not any((text or "").strip() for text in original_texts):
        return texts, {"enabled": False}

    if any(
        marker in (text or "")
        for text in original_texts
        for marker in ("<documents", "<document", "[ln:", "[id_doc:")
    ):
        if is_list:
            compressed_items: list[str] = []
            item_traces: list[dict] = []
            for text in original_texts:
                compressed_item, item_trace = await _compress_preserving_line_markers(
                    text or "", endpoint, ratio
                )
                compressed_items.append(compressed_item)
                item_traces.append(item_trace)
            return compressed_items, {
                "enabled": any(trace.get("enabled") for trace in item_traces),
                "endpoint": endpoint,
                "structured_preserved": True,
                "items": item_traces,
                "original_chars": sum(len(text or "") for text in original_texts),
                "compressed_chars": sum(len(text or "") for text in compressed_items),
            }

        return await _compress_preserving_line_markers(str(texts or ""), endpoint, ratio)

    data = await _post_compression(endpoint, texts, ratio)
    if is_list:
        compressed_list = data.get("compressed_prompt_list")
        if isinstance(compressed_list, list) and len(compressed_list) == len(texts):
            compressed: str | list[str] = [str(item) for item in compressed_list]
        else:
            compressed = texts
    else:
        compressed = str(data.get("compressed_prompt") or data.get("compressed_text") or texts)

    compressed_texts = compressed if isinstance(compressed, list) else [compressed]
    return compressed, {
        "enabled": True,
        "endpoint": endpoint,
        "original_chars": sum(len(text or "") for text in original_texts),
        "compressed_chars": sum(len(text or "") for text in compressed_texts),
        "origin_tokens": data.get("origin_tokens"),
        "compressed_tokens": data.get("compressed_tokens"),
        "ratio": data.get("ratio"),
        "rate": data.get("rate"),
    }


def _extract_xml_documents_block(context: str | None) -> str | None:
    if not context:
        return None
    match = re.search(r"(<documents>[\s\S]*?</documents>)", context)
    if match:
        return match.group(1)
    return None


async def long_context_query_stream(
    query: str,
    documents: list[dict],
    global_config: dict,
    history_messages: list | None = None,
    system_prompt: str | None = None,
    llm_kwargs: dict | None = None,
):
    """
    Async generator that sends ALL document texts as context to a long-context
    model and streams the response back.  Bypasses RAG retrieval entirely.

    Yields the same NDJSON event types as kg_query_stream:
      thinking, context, meta, token, error
    """
    total_start_time = time.time()
    step_timings: dict[str, float] = {}
    llm_kwargs = llm_kwargs or {}

    # 1. Emit a thinking step so the UI shows progress
    yield _as_event(
        {
            "type": "thinking",
            "step": {
                "id": "long_context_prep",
                "type": "reasoning",
                "title": "Preparando contexto longo (todos os documentos)",
                "status": "in_progress",
                "items": [f"{len(documents)} documento(s) carregado(s)"],
            },
        }
    )

    # 2. Build the mega-context from all document texts
    doc_parts: list[str] = []
    source_items: list[dict] = []
    for idx, doc in enumerate(documents):
        filename = doc.get("filename", f"documento_{idx + 1}")
        content = doc.get("content", "")
        if not content:
            continue
        doc_parts.append(
            f'<document id="{doc.get("id")}">\n'
            f"<source>{filename}</source>\n"
            f"<content>\n{content}\n</content>\n"
            f"</document>"
        )
        source_items.append(
            {
                "source_filename": filename,
                "content": content[:500] + ("..." if len(content) > 500 else ""),
                "document_id": doc.get("id"),
                "page_number": None,
            }
        )

    full_context = "<documents>\n" + "\n\n".join(doc_parts) + "\n</documents>"
    step_timings["Preparação de Contexto"] = round(time.time() - total_start_time, 2)

    # 3. Complete the thinking step
    yield _as_event(
        {
            "type": "thinking",
            "step": {
                "id": "long_context_prep",
                "type": "reasoning",
                "title": "Preparando contexto longo (todos os documentos)",
                "status": "completed",
                "items": [
                    f"{len(documents)} documento(s) carregado(s)",
                    f"Tamanho total do contexto: ~{len(full_context):,} caracteres",
                ],
                "metadata": {"duration_s": step_timings.get("Preparação de Contexto", 0.0)},
            },
        }
    )

    # 4. Emit context (sources) for the citation sidebar
    yield _as_event({"type": "context", "data": source_items})

    usr_prompts = global_config.get("system_prompts", {})
    if not system_prompt:
        rag_base = usr_prompts.get("rag_response") or PROMPTS["rag_response"]
        system_prompt = rag_base.format(
            context_data="{context_data}",
            response_type="um resumo detalhado das informações",
            scope_block="",
        )

    system_prompt += (
        "\n\n---AVISO IMPORTANTE SOBRE MODO LONG CONTEXT---\n"
        "Você está processando o(s) documento(s) em sua TOTALIDADE. "
        "Você DEVE citar os documentos usando o id_doc fornecido nas tags <document> para "
        "comprovar suas afirmações.\n"
        "REGRAS OBRIGATÓRIAS:\n"
        "1. Descreva SOMENTE fatos, tópicos ou seções que aparecem EXPLICITAMENTE "
        "nos documentos fornecidos.\n"
        "2. NÃO invente, infira ou 'complete' partes que não estejam no texto.\n"
        "3. Cada seção ou fato mencionado DEVE ter uma citação [id_doc:X] válida.\n"
        "4. NUNCA cite um [id_doc] que não esteja explícito nas tags <document>."
    )

    if "{context_data}" in system_prompt:
        final_system_prompt = system_prompt.replace("{context_data}", full_context)
    else:
        final_system_prompt = f"{system_prompt}\n\n{full_context}"

    retrieval_info = {
        "mode": "long_context",
        "document_count": len(documents),
        "context_chars": len(full_context),
        "user_query": query,
        "system_prompt": final_system_prompt[:2500]
        + "\n... [Restante do contexto truncado para não travar a interface] ..."
        if len(final_system_prompt) > 2500
        else final_system_prompt,
        "history_messages": history_messages or [],
    }

    yield _as_event({"type": "meta", "data": retrieval_info})

    # 6. Resolve streaming function and call the LLM
    use_model_func = global_config["llm_model_func"]
    stream_func = _resolve_stream_func(global_config, use_model_func, llm_kwargs)

    safe_kwargs = dict(llm_kwargs)
    safe_kwargs.pop("model", None)
    _llm_provider_raw = safe_kwargs.pop("provider", "")
    # Strip internal routing keys that must never reach the LLM API (except audit keys which are popped by the wrappers)
    for _internal_key in ("vcd_mode", "agent_mode", "namespace"):
        safe_kwargs.pop(_internal_key, None)
    # Re-inject model so stream functions (e.g. openai_complete_stream) can find it
    safe_kwargs["model"] = global_config.get("llm_model_name", "")

    # Ensure max_tokens is set (reasoning models need large budgets)
    _is_custom = str(_llm_provider_raw).lower() in ("custom", "")
    if "max_tokens" not in safe_kwargs and "max_completion_tokens" not in safe_kwargs:
        safe_kwargs["max_tokens"] = 8192 if _is_custom else 4096

    # Structural fix: disable thinking mode for custom/local models.
    # Small models (Qwen 0.8B) waste all tokens on <think> reasoning and produce
    # zero content. By disabling thinking via the vLLM/Qwen API parameter,
    # the model spends 100% of its token budget on the actual answer.
    if _is_custom:
        existing_extra = safe_kwargs.pop("extra_body", {}) or {}
        ct_kwargs = existing_extra.get("chat_template_kwargs", {})
        ct_kwargs.setdefault("enable_thinking", False)
        existing_extra["chat_template_kwargs"] = ct_kwargs
        safe_kwargs["extra_body"] = existing_extra

    generation_start_time = time.time()

    try:
        if stream_func is None:
            # Fallback: non-streaming call
            response = await use_model_func(
                query,
                system_prompt=final_system_prompt,
                history_messages=history_messages or [],
                **safe_kwargs,
            )
            yield _as_event({"type": "token", "content": response})

        else:
            # --- Native Reasoning Filter (same as kg_query_stream) ---
            _in_reasoning = False
            _reasoning_buf: list[str] = []
            _reasoning_step_emitted = False
            _has_content_tokens = False

            async for token in stream_func(
                query,
                system_prompt=final_system_prompt,
                history_messages=history_messages or [],
                **safe_kwargs,
            ):
                if token.strip() == "<think>" or token.strip().startswith("<think>"):
                    _in_reasoning = True
                    if not _reasoning_step_emitted:
                        yield _as_event(
                            {
                                "type": "thinking",
                                "step": {
                                    "id": "llm_reasoning",
                                    "type": "reasoning",
                                    "title": "Raciocínio do modelo",
                                    "status": "in_progress",
                                    "items": [],
                                },
                            }
                        )
                        _reasoning_step_emitted = True
                    continue

                if _in_reasoning:
                    if "</think>" in token:
                        _in_reasoning = False
                        summary = "".join(_reasoning_buf).strip()
                        if len(summary) > 500:
                            summary = summary[:500] + "…"
                        yield _as_event(
                            {
                                "type": "thinking",
                                "step": {
                                    "id": "llm_reasoning",
                                    "type": "reasoning",
                                    "title": "Raciocínio do modelo",
                                    "status": "completed",
                                    "items": [summary] if summary else [],
                                },
                            }
                        )
                        after = token.split("</think>", 1)[1]
                        if after and after.strip():
                            _has_content_tokens = True
                            yield _as_event({"type": "token", "content": after})
                    else:
                        _reasoning_buf.append(token)
                    continue

                _has_content_tokens = True
                yield _as_event({"type": "token", "content": token})

            # FALLBACK: reasoning-only model (no content tokens)
            # With enable_thinking=false this path should no longer trigger.
            # If it does, emit the raw text — the model genuinely failed.
            if _reasoning_step_emitted and not _has_content_tokens and _reasoning_buf:
                full_reasoning = "".join(_reasoning_buf).strip()
                if full_reasoning:
                    clean = re.sub(r"</?think>", "", full_reasoning).strip()
                    logger.warning(
                        f"[long_context] Model produced only reasoning "
                        f"({len(full_reasoning)} chars) despite enable_thinking=false."
                    )
                    yield _as_event({"type": "token", "content": clean})

        step_timings["Geração de Resposta"] = round(time.time() - generation_start_time, 2)
        step_timings["Tempo Total"] = round(time.time() - total_start_time, 2)
        retrieval_info["step_timings"] = step_timings
        yield _as_event({"type": "meta", "data": retrieval_info})

    except Exception as e:
        logger.error(f"Error in long_context_query_stream: {e}", exc_info=True)
        yield _as_event({"type": "error", "content": str(e)})


def _resolve_stream_func(global_config: dict, use_model_func, llm_kwargs: dict | None = None):
    llm_kwargs = llm_kwargs or {}
    llm_provider = str(llm_kwargs.get("provider", "")).lower()
    llm_model_name = str(global_config.get("llm_model_name", "")).lower()
    func_name = getattr(use_model_func, "__name__", "")
    func_repr = f"{func_name} {use_model_func}".lower()

    # Check provider-based routing FIRST — prevents model-name false positives
    # (e.g. "google/gemini-flash-1.5" on OpenRouter being routed to native Gemini API)
    if llm_provider in ("openai", "custom", "mimo", "openrouter", "deepinfra", "openai_oauth"):
        return openai_complete_stream
    if llm_provider in ("gemini", "google_oauth"):
        return gemini_complete_stream
    if llm_provider == "deepseek":
        return deepseek_complete_stream
    # Fallback: check model name for cases where provider is empty/unknown
    if "deepseek" in llm_model_name or "deepseek" in func_repr:
        return deepseek_complete_stream
    if "gemini" in llm_model_name or "gemini" in func_repr:
        return gemini_complete_stream
    if "openai" in llm_model_name or "gpt" in llm_model_name or "claude" in llm_model_name:
        return openai_complete_stream
    return None


async def kg_query_stream(
    query,
    knowledge_graph_inst: BaseGraphStorage,
    entities_vdb: BaseVectorStorage,
    relationships_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
    global_config: dict,
    hashing_kv: BaseKVStorage | None = None,
    full_docs_db: BaseKVStorage | None = None,
    chunks_vdb: BaseVectorStorage | None = None,
    retrieval_query: str | None = None,
):
    """
    Async generator that yields NDJSON events:
    - thinking
    - context
    - meta
    - token
    - error
    """
    total_start_time = time.time()
    step_timings = {}

    use_model_func = global_config["llm_model_func"]
    llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}
    llm_provider = str(llm_kwargs.get("provider", "")).lower()
    llm_model_name = str(global_config.get("llm_model_name", "")).lower()

    is_agent_mode = llm_kwargs.get("agent_mode", False)
    is_vcd_mode = llm_kwargs.get("vcd_mode", False)

    logger.info(
        f"DEBUG STREAM: llm_provider={llm_provider}, agent_mode={is_agent_mode}, vcd_mode={is_vcd_mode}"
    )

    # “SOTA 2026 cools — active flag telemetry” “audit”
    _sota_addon = (global_config or {}).get("addon_params", {}) or {}
    _sota_flags = {
        k: _sota_addon.get(k)
        for k in (
            "use_synthesis_v2",
            "late_expansion_enabled",
            "enable_query_decomposition",
            "hub_aware_enabled",
            "mmr_entity_only_enabled",
            "citation_fuzzy_threshold",
        )
        if _sota_addon.get(k) is not None
    }
    if _sota_flags:
        logger.info(f"[SOTA-2026] flags ativas: {_sota_flags}")

    # ── VCD Mode: VeritasGate Proof-Gated Generation ──
    if is_vcd_mode:
        from pathyderm.generation.vcd.pipeline import vcd_query_stream

        async for event_str in vcd_query_stream(
            query=query,
            knowledge_graph_inst=knowledge_graph_inst,
            entities_vdb=entities_vdb,
            relationships_vdb=relationships_vdb,
            text_chunks_db=text_chunks_db,
            query_param=query_param,
            global_config=global_config,
            hashing_kv=hashing_kv,
            full_docs_db=full_docs_db,
            chunks_vdb=chunks_vdb,
        ):
            yield event_str
        return

    # “Guard: models <3B do not support tool-calling agency ““
    # Small models (1-2B) do not follow the tool calls protocol: try
    # respond directly, are blocked by leaked_answer_blocked, and enter into
    # max_output_recovery loop without ever calling a tool. Result:
    # 5+ minutes of latency with 0 facts discovered
    # for direct RAG (FocusedQA) pipeline, which works perfectly with
    # Small models.
    if is_agent_mode:
        _MIN_AGENT_PARAMS_B = 3.0
        try:
            from pathyderm.retrieval.preflight import estimate_model_capability

            _cap = estimate_model_capability(llm_provider, llm_model_name, global_config)
            _est_b = _cap.get("est_params_b", 0.0)
            if 0 < _est_b < _MIN_AGENT_PARAMS_B:
                logger.warning(
                    f"[AgentGuard] Modelo ~{_est_b}B (<{_MIN_AGENT_PARAMS_B}B) — "
                    f"degradando agent_mode para RAG direto (FocusedQA). "
                    f"Modelos <3B não suportam tool-calling de forma confiável."
                )
                is_agent_mode = False
                yield _as_event(
                    {
                        "type": "thinking",
                        "step": {
                            "id": "agent_guard_downgrade",
                            "type": "reasoning",
                            "title": f"⚠️ Modelo muito pequeno (~{_est_b}B) — modo agente desativado",
                            "status": "completed",
                            "items": [
                                f"Modelos com menos de {_MIN_AGENT_PARAMS_B}B parâmetros não suportam "
                                f"tool-calling de forma confiável. Usando busca RAG direta.",
                            ],
                        },
                    }
                )
        except Exception as _guard_err:
            logger.debug(f"[AgentGuard] Probe falhou (non-fatal): {_guard_err}")

    if is_agent_mode:

        class MockRagInstance:
            pass

        mock_rag = MockRagInstance()
        mock_rag.chunk_entity_relation_graph = knowledge_graph_inst
        mock_rag.entities_vdb = entities_vdb
        mock_rag.relationships_vdb = relationships_vdb
        mock_rag.text_chunks = text_chunks_db
        mock_rag.full_docs = full_docs_db
        mock_rag.chunks_vdb = chunks_vdb

        namespace = llm_kwargs.get("namespace", "default")
        thread_uuid = llm_kwargs.get("thread_uuid", "unknown_thread")

        from pathyderm.agents.agent_engine import agent_query_stream

        # Inject user's top_k preference into global_config for the agent tools to respect
        global_config["retrieval_top_k"] = query_param.top_k

        # --- Query Rewriting for Agent TOC/Search: resolve ambiguous references ---
        # CRITICAL: The rewrite MUST happen BEFORE the first yield.
        # If we yield an in_progress event and then await the LLM call, the await
        # cannot run until the client drains the yield via TCP. If the browser tab
        # is throttled or backgrounded, the TCP window fills and the yield blocks
        # for 30-60s — making the UI appear stuck on "Contextualizando...".
        # Solution: run the rewrite eagerly, then emit both events together.
        agent_query = query
        _rewrite_done = False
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
                    agent_query = rewritten
                    logger.info(f"Agent query rewritten: '{query}' → '{rewritten}'")
                _rewrite_done = True
            except Exception as e:
                logger.warning(f"Agent query rewriting failed (non-fatal): {e}")
                _rewrite_done = True

        # Now emit the thinking events — these yield immediately with no blocking
        # await between them, so TCP backpressure cannot stall the pipeline.
        if query_param.history_messages:
            yield _as_event(
                {
                    "type": "thinking",
                    "step": {
                        "id": "agent_boot_rewrite",
                        "type": "reasoning",
                        "title": "Contextualizando histórico de conversa",
                        "status": "in_progress",
                        "items": [],
                    },
                }
            )
            yield _as_event(
                {
                    "type": "thinking",
                    "step": {
                        "id": "agent_boot_rewrite",
                        "type": "reasoning",
                        "status": "completed",
                    },
                }
            )

        # Respect user's agent_max_iterations setting (0 = use default of 8)
        _user_max_iter = global_config.get("agent_max_iterations", 0) or 0
        _effective_max_iter = _user_max_iter if _user_max_iter > 0 else 8

        # Involves the stream with the trace recordr to persist the run in
        # `agent_traces` (restore lost functionality in migration of
        # Slices). Does not modify the NDJSON contract — only intercepts each
        # Yield to enrich and record in the bank in background thread.
        from pathyderm.agents.trace_recorder import record_agent_trace

        _agent_stream = agent_query_stream(
            query=agent_query,
            rag_instance=mock_rag,
            global_config=global_config,
            thread_uuid=thread_uuid,
            namespace=namespace,
            max_iterations=_effective_max_iter,
            history_messages=query_param.history_messages,
        )
        _model_name = global_config.get("llm_model_name", "unknown")
        async for event_str in record_agent_trace(
            _agent_stream,
            thread_uuid=thread_uuid,
            model_name=_model_name,
            query=agent_query,
        ):
            yield event_str

        return

    yield _as_event(
        {
            "type": "thinking",
            "step": {
                "id": "intent",
                "type": "reasoning",
                "title": "Analisando intenção e extraindo palavras-chave",
                "status": "in_progress",
                "items": [],
            },
        }
    )

    example_number = global_config.get("addon_params", {}).get("example_number")
    if example_number and example_number < len(PROMPTS["keywords_extraction_examples"]):
        examples = "\n".join(PROMPTS["keywords_extraction_examples"][: int(example_number)])
    else:
        examples = "\n".join(PROMPTS["keywords_extraction_examples"])

    language = global_config.get("addon_params", {}).get("language", PROMPTS["DEFAULT_LANGUAGE"])
    hl_keywords = []
    ll_keywords = []
    # --- Query Rewriting: resolve ambiguous references using conversation history ---
    if not retrieval_query and query_param.history_messages:
        try:
            from .query_rewriter import rewrite_query_for_retrieval

            rewritten = await rewrite_query_for_retrieval(
                query=query,
                history_messages=query_param.history_messages,
                llm_func=use_model_func,
                global_config=global_config,
            )
            if rewritten and rewritten != query:
                retrieval_query = rewritten
                yield _as_event(
                    {
                        "type": "thinking",
                        "step": {
                            "id": "query_rewrite",
                            "type": "reasoning",
                            "title": "Contextualizando pergunta",
                            "status": "completed",
                            "items": [
                                f"Pergunta original: {query}",
                                f"Pergunta reformulada: {rewritten}",
                            ],
                        },
                    }
                )
        except Exception as e:
            logger.warning(f"Query rewriting failed (non-fatal): {e}")

    effective_query = (retrieval_query or query).strip()
    usr_prompts = global_config.get("system_prompts", {})
    kw_prompt_base = usr_prompts.get("keywords_extraction") or PROMPTS["keywords_extraction"]
    kw_prompt = kw_prompt_base.format(
        query=effective_query,
        examples=examples,
        language=language,
    )

    intent_start_time = time.time()

    # “Focused QA: redirects kw extraction to the main LLM” –
    # `keyword_extraction_model` often points to a local server
    # custom (qwen3.5-0.8b-server) that hangs in reasoning (we saw 287s in a
    # real case). On the focused QA (default) path, force the kw extraction to
    # use the same chat model (DeepInfra) with thinking OFF — fast and
    # deterministico.
    _focused_qa = bool(global_config.get("addon_params", {}).get("use_focused_qa", True))
    kw_model_spec = global_config.get("keyword_extraction_model")
    if _focused_qa:
        # Repoint to default_chat_model (which comes in llm_model_kwargs/global_config)
        _main_model_name = global_config.get("llm_model_name") or ""
        _main_provider = (llm_kwargs.get("provider") or "").lower()
        if _main_model_name and _main_provider in (
            "openai",
            "deepseek",
            "deepinfra",
            "openrouter",
            "jina",
            "mimo",
            "custom",
        ):
            kw_model_spec = f"{_main_provider}:{_main_model_name}"
            logger.info(f"[FocusedQA] kw_extraction redirecionado para {kw_model_spec}")

    try:
        # Use a dedicated fast model for keyword extraction if configured
        if kw_model_spec and ":" in kw_model_spec:
            kw_provider, kw_model = kw_model_spec.split(":", 1)
            from pathyderm.llm import openai_complete_if_cache

            # Resolve API key from dedicated keys dict, fallback to main key
            kw_api_keys = global_config.get("keyword_extraction_api_keys", {}) or {}
            kw_api_key = kw_api_keys.get(kw_provider) or llm_kwargs.get("api_key", "")
            # Map provider to standard base URLs
            provider_urls = {
                "openai": "https://api.openai.com/v1",
                "deepseek": "https://api.deepseek.com",
                "openrouter": "https://openrouter.ai/api/v1",
                "deepinfra": "https://api.deepinfra.com/v1/openai",
                "mimo": "https://api.xiaomimimo.com/v1",
            }
            kw_base_url = provider_urls.get(kw_provider, llm_kwargs.get("base_url", ""))
            logger.info(f"Using dedicated keyword extraction model: {kw_provider}:{kw_model}")
            # Avoid temperature=0 for reasoning models (o1, o3, deepseek-reasoner) and Scout
            mdl_lower = kw_model.lower()
            is_reasoning = (
                (mdl_lower.startswith("o") and ("o1" in mdl_lower or "o3" in mdl_lower))
                or "reason" in mdl_lower
                or "think" in mdl_lower
                or "flash-lite" in mdl_lower
                or "scout" in mdl_lower
            )

            kwargs = {
                "model": kw_model,
                "prompt": kw_prompt,
                "api_key": kw_api_key,
                "base_url": kw_base_url,
                "response_format": {"type": "json_object"},
                "thread_uuid_for_audit": llm_kwargs.get("thread_uuid"),
                "folder_id_for_audit": llm_kwargs.get("folder_id"),
                "max_tokens": 500,  # Hard cap: keyword extraction should never exceed this
            }
            if not is_reasoning:
                kwargs["temperature"] = 0.01
            # Always disables thinking for keyword extraction to avoid locking on reaction models,
            # whether or not to be in focused_qa.
            kwargs["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}

            try:
                result = await openai_complete_if_cache(**kwargs)
            except BaseException as e:
                if "temperature" in str(e).lower() or "unsupported" in str(e).lower():
                    logger.warning(f"Keyword extraction retry without temperature (Error: {e})")
                    kwargs.pop("temperature", None)
                    result = await openai_complete_if_cache(**kwargs)
                else:
                    raise e
        else:
            # [MIDIFIED BY USER] Bypassing LLM call for keywords
            # result = await use_model_func(kw_prompt, keyword_extraction=True)
            result = "{}"
        step_timings["Extração de Intenção"] = round(time.time() - intent_start_time, 2)

        # Log raw result for diagnostics (critical for debugging small models)
        logger.info(
            f"Keyword extraction raw result ({len(result) if result else 0} chars): "
            f"{(result[:300] + '...') if result and len(result) > 300 else result}"
        )

        # Sanitize <think>...</think> from result before JSON parsing.
        # Local models (e.g. Qwen) may wrap output in reasoning tags.
        if result and "<think>" in result:
            import re as _re

            result = _re.sub(r"<think>[\s\S]*?</think>\s*", "", result)
            # If <think> was opened but never closed, strip from <think> onwards
            if "<think>" in result:
                result = result[: result.index("<think>")]
            logger.info(
                f"Keyword extraction after <think> sanitization ({len(result)} chars): "
                f"{(result[:300] + '...') if len(result) > 300 else result}"
            )

        match = re.search(r"\{.*\}", result, re.DOTALL)
        if match:
            keywords_data = json.loads(match.group(0))
            hl_keywords = keywords_data.get("high_level_keywords", [])
            ll_keywords = keywords_data.get("low_level_keywords", [])
        else:
            logger.warning(
                "Keyword extraction: no JSON found in result. "
                "Falling back to original query as keywords."
            )
    except Exception as e:
        logger.warning(f"Failed to perform/parse keyword extraction for stream mode: {e}")
        step_timings["Extração de Intenção"] = round(time.time() - intent_start_time, 2)

        error_msg = f"Erro na extração de palavras-chave: {e!s}"
        if "401" in str(e) or "api key" in str(e).lower():
            error_msg = "Erro de Autenticação (401): Chave de API inválida/ausente no provedor de extração. O Grafo de Conhecimento NÃO PÔDE ser acionado."

        yield _as_event(
            {
                "type": "thinking",
                "step": {
                    "id": "intent",
                    "type": "reasoning",
                    "title": "⚠️ Falha na Extração de Palavras-chave",
                    "status": "error",
                    "items": [error_msg],
                    "metadata": {"duration_s": step_timings.get("Extração de Intenção", 0.0)},
                },
            }
        )

        hl_keywords = []
        ll_keywords = []

    # Clean up keywords: strip whitespace/newlines from each keyword
    hl_keywords = [kw.strip() for kw in hl_keywords if kw and kw.strip()]
    ll_keywords = [kw.strip() for kw in ll_keywords if kw and kw.strip()]

    # Quality gate: detect when LLM just echoed the query back as a single keyword.
    # Small models often return {"high_level": ["<query>"], "low_level": ["<query>"]}
    # instead of extracting keywords. Clear them so context_builder uses original_query
    # for semantic VDB search (which is more effective than searching with a question sentence).
    _query_normalized = effective_query.lower().strip().rstrip("?!.")

    def _is_echo(kw_list: list) -> bool:
        if len(kw_list) != 1:
            return False
        kw_norm = kw_list[0].lower().strip().rstrip("?!.")
        return kw_norm == _query_normalized or (
            len(kw_norm) > 10 and (kw_norm in _query_normalized or _query_normalized in kw_norm)
        )

    if _is_echo(hl_keywords) and _is_echo(ll_keywords):
        logger.warning(
            f"Keyword extraction echoed query back: {hl_keywords}. "
            f"Clearing — context_builder will use original_query directly."
        )
        hl_keywords = []
        ll_keywords = []

    # When keywords are empty, context_builder._build_query_context falls back to
    # original_query for VDB search (structural fix, same pattern as LightRAG L3257).
    # No need for a local keyword extractor here.
    _kw_fallback_used = not hl_keywords and not ll_keywords
    if _kw_fallback_used:
        logger.info(
            f"Keywords empty after extraction — context_builder will use "
            f"original_query for graph search: {effective_query!r}"
        )

    if not hl_keywords and ll_keywords:
        hl_keywords = ll_keywords.copy()
    elif not ll_keywords and hl_keywords:
        ll_keywords = hl_keywords.copy()

    all_keywords = list({*hl_keywords, *ll_keywords})
    _intent_items = all_keywords if all_keywords else [effective_query]
    if _kw_fallback_used:
        _intent_items.append("⚠️ Extração automática falhou — buscando com a pergunta diretamente")
    yield _as_event(
        {
            "type": "thinking",
            "step": {
                "id": "intent",
                "type": "reasoning",
                "title": "Analisando intenção e extraindo palavras-chave",
                "status": "completed",
                "items": _intent_items,
                "metadata": {"duration_s": step_timings.get("Extração de Intenção", 0.0)},
            },
        }
    )

    yield _as_event(
        {
            "type": "thinking",
            "step": {
                "id": "graph",
                "type": "reasoning",
                "title": "Buscando contexto na base de conhecimento",
                "status": "in_progress",
                "items": [],
            },
        }
    )

    context = None
    context_data = None
    retrieval_info = None

    ll = ", ".join(ll_keywords) if ll_keywords else ""
    hl = ", ".join(hl_keywords) if hl_keywords else ""

    # “focused_qa engine: pipeline extractive (rerank + fusion + top-N)”
    # Default path of factual QA after unification. Default ON; only shut down
    # via advanced_config.use_focused_qa=explicit false.
    _addon = global_config.get("addon_params", {}) or {}
    _use_focused_qa = bool(_addon.get("use_focused_qa", True))
    if _use_focused_qa and not is_agent_mode:
        from dataclasses import replace as _replace

        _ap = global_config.get("addon_params", {}) or {}
        # Settings-driven, no fallback. The 3 K's have been validated in rag_manager:
        #   - query_param.top_k = default_chat_chunks (k base, retrieval)
        #   - addon_params.rerank_pool_k (pool de rerank)
        #   - addon_params.final_context_k (top_n final)
        # If you're missing, you're lifting ValueError.
        if not query_param.top_k:
            raise ValueError(
                "[FocusedQA] query_param.top_k não definido. "
                "Configure default_chat_chunks no UI/DB."
            )
        _pool = _ap.get("rerank_pool_k")
        _top_n = _ap.get("final_context_k")
        if _pool is None or _top_n is None:
            raise ValueError(
                "[FocusedQA] addon_params incompleto. "
                f"pool={_pool}, top_n={_top_n}. Configure no UI."
            )
        _user_text_budget = query_param.max_token_for_text_unit or 32000
        query_param = _replace(
            query_param,
            top_k=int(query_param.top_k),
            max_token_for_text_unit=_user_text_budget,
        )
        logger.info(
            f"[FocusedQA] settings: k_base={query_param.top_k}, rerank_pool={_pool}, top_n={_top_n}"
        )

    # ── Query Decomposition (Semana 2, multi-hop) ──
    # Heuristic detector (free) decides if the question is multi-hop.
    # If yes and flag opt-in on, +1 LLM call decomposes into sub-questions.
    # Sub-questions have seen expansion_queries from _build_query_context
    # (vector + BM25 extra; without replicating grafo/reranker).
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
                _q_norm = query.strip().lower()
                expansion_queries = [sq for sq in _sub_qs if sq.strip().lower() != _q_norm]
                decomposition_report["sub_questions"] = _sub_qs
                decomposition_report["expansion_queries"] = expansion_queries
                if expansion_queries:
                    logger.info(
                        f"[QueryDecomp] multi-hop detected; decomposed into "
                        f"{len(_sub_qs)} sub-queries "
                        f"({len(expansion_queries)} added as expansion)"
                    )
            else:
                decomposition_report["sub_questions"] = [query]
        except Exception as e:
            logger.warning(f"[QueryDecomp] falhou (non-fatal): {type(e).__name__}: {e}")
            decomposition_report["error"] = str(e)

    import asyncio

    emit_queue = asyncio.Queue()

    async def _on_step(step_data):
        await emit_queue.put(step_data)

    retrieval_start_time = time.time()

    build_task = asyncio.create_task(
        _build_query_context(
            [ll, hl],
            knowledge_graph_inst,
            entities_vdb,
            relationships_vdb,
            text_chunks_db,
            query_param,
            cast(BaseKVStorage, full_docs_db),
            cast(BaseVectorStorage, chunks_vdb),
            original_query=query,
            global_config=global_config,
            expansion_queries=expansion_queries if expansion_queries else None,
            on_step=_on_step,
        )
    )

    # Consume the event queue and emit to the frontend while the builder runs
    while not build_task.done() or not emit_queue.empty():
        try:
            step_data = await asyncio.wait_for(emit_queue.get(), timeout=0.1)
            event_payload = {
                "id": step_data["id"],
                "type": "reasoning",
                "status": step_data["status"],
            }
            if "title" in step_data:
                event_payload["title"] = step_data["title"]

            yield _as_event({"type": "thinking", "step": event_payload})
            emit_queue.task_done()
        except TimeoutError:
            pass

    # When the task ends, we get the results
    context, context_data, retrieval_info = await build_task
    if retrieval_info is not None and decomposition_report:
        retrieval_info["decomposition"] = decomposition_report
    _total_retrieval_time = time.time() - retrieval_start_time
    _debug_info = retrieval_info.get("debug", {}) if retrieval_info else {}
    _rerank_time = _debug_info.get("rerank_time", 0.0)
    _embedding_api_time = _debug_info.get("embedding_api_time", 0.0)
    _db_search_time = _debug_info.get("db_search_time", 0.0)
    _search_time = _total_retrieval_time - _rerank_time

    # Granularity: subdivide Search Vetores/Grafo Embedding API + Bank Search
    if _embedding_api_time > 0:
        step_timings["Embedding API"] = round(_embedding_api_time, 2)
    if _db_search_time > 0:
        step_timings["Busca no Banco"] = round(_db_search_time, 2)
    # Tempo residual (BM25, overhead, dedup, etc.)
    _residual = _search_time - _embedding_api_time - _db_search_time
    if _residual > 0.5:
        step_timings["Busca (outros)"] = round(_residual, 2)
    elif _embedding_api_time == 0 and _db_search_time == 0:
        # Fallback: If we don't have sub-times, show the total as before
        step_timings["Busca de Vetores/Grafo"] = round(_search_time, 2)
    if _rerank_time > 0:
        step_timings["Rerank Semântico"] = round(_rerank_time, 2)

    compression_trace = None
    if _addon.get("llm_context_compression_enabled"):
        compression_endpoint = str(_addon.get("llm_context_compression_endpoint") or "").strip()
        try:
            compression_ratio = float(_addon.get("llm_context_compression_ratio", 0.5) or 0.5)
        except (TypeError, ValueError):
            compression_ratio = 0.5
        compression_ratio = max(0.05, min(1.0, compression_ratio))

        if compression_endpoint:
            try:
                if context:
                    context, compression_trace = await _compress_context_for_llm(
                        context,
                        compression_endpoint,
                        compression_ratio,
                    )

                if context_data:
                    content_indices: list[int] = []
                    contents: list[str] = []
                    for idx, chunk in enumerate(context_data):
                        if isinstance(chunk, dict) and (chunk.get("content") or "").strip():
                            content_indices.append(idx)
                            contents.append(str(chunk.get("content") or ""))
                    if contents:
                        compressed_contents, chunk_trace = await _compress_context_for_llm(
                            contents,
                            compression_endpoint,
                            compression_ratio,
                        )
                        if isinstance(compressed_contents, list) and len(
                            compressed_contents
                        ) == len(content_indices):
                            next_context_data = [
                                dict(item) if isinstance(item, dict) else item
                                for item in context_data
                            ]
                            for pos, compressed in zip(content_indices, compressed_contents):
                                if isinstance(next_context_data[pos], dict):
                                    next_context_data[pos]["content"] = compressed
                            context_data = next_context_data
                        if compression_trace:
                            compression_trace["chunks"] = chunk_trace
                        else:
                            compression_trace = {"chunks": chunk_trace}
            except Exception as err:
                logger.warning(f"[ContextCompression] failed: {err}")
                compression_trace = {
                    "enabled": True,
                    "endpoint": compression_endpoint,
                    "error": str(err),
                }

    graph_items = []
    if retrieval_info and retrieval_info.get("graph_found"):
        graph_items.append("Entidades e relações localizadas no grafo")
    if retrieval_info and retrieval_info.get("vector_found"):
        graph_items.append("Chunks recuperados via busca vetorial")
    if retrieval_info and retrieval_info.get("bm25_found"):
        graph_items.append("Resultados encontrados via busca lexical (BM25)")

    yield _as_event(
        {
            "type": "thinking",
            "step": {
                "id": "graph",
                "type": "reasoning",
                "title": "Buscando contexto na base de conhecimento",
                "status": "completed",
                "items": graph_items,
                "metadata": {"duration_s": round(_total_retrieval_time, 2)},
            },
        }
    )

    retrieval_info_dict: dict[str, object] = (
        {str(k): v for k, v in retrieval_info.items()} if isinstance(retrieval_info, dict) else {}
    )

    # Inject extracted keywords to Debug UI
    retrieval_info_dict["extracted_keywords"] = {
        "high_level": hl_keywords,
        "low_level": ll_keywords,
    }

    usr_prompts = global_config.get("system_prompts", {})

    # Synchronized with FocusedQA bypass gate on LLM call (line ~1390):
    # when bypass=True, DO NOT use minimalist extractive prompt — it instructs
    # the model to be answered "Not found in documents." in case of lack of
    # literal match, which regresses to the 30 chars reply in typo queries
    # or paraphrase. Under bypass falls into normal rag_response.
    _focused_qa_bypass_for_prompt = bool(
        (global_config.get("addon_params", {}) or {}).get("focused_qa_stream_bypass", True)
    )

    if context is None:
        sys_prompt = usr_prompts.get("general_chat_response") or PROMPTS["general_chat_response"]
        context_data = []
        retrieval_info_dict["fallback"] = True
        retrieval_info_dict["context"] = "Nenhum contexto recuperado."
    elif (
        _use_focused_qa
        and not is_agent_mode
        and not query_param.system_prompt
        and not _focused_qa_bypass_for_prompt
    ):
        # Prompt extractive minimalist: 4× more accurate than the "stricter auditor"
        # with Qwen 0.8B. Small models do not follow complex rules — how much
        # Simpler the prompt, more precise.
        prompt_context = _extract_xml_documents_block(context) or context
        sys_prompt = (
            "Extraia a resposta literal dos documentos fornecidos. Sem paráfrase, "
            "sem invenção. Se a informação não estiver nos documentos, diga "
            "exatamente: 'Não encontrado nos documentos.'\n\n"
            f"DOCUMENTOS:\n{prompt_context}\n\n"
            "INSTRUÇÃO: Responda APENAS com o trecho literal que responde à pergunta. "
            "Preserve identificadores (#id, Id., códigos, valores) exatamente como aparecem."
        )
    elif query_param.system_prompt:
        if "{context_data}" in query_param.system_prompt:
            sys_prompt = query_param.system_prompt.format(context_data=context)
        else:
            sys_prompt = f"{query_param.system_prompt}\n\n{context}"
    else:
        # Synthesis v2: opt-in prompt that allows auditable composite synthesis
        # with format [N:"span"]. Validated post-LLM via citation_resolver.
        # Flag: addon_params.use_synthesis_v2 (default False).
        _use_synthesis_v2 = bool(
            (global_config or {}).get("addon_params", {}).get("use_synthesis_v2", False)
        )
        if _use_synthesis_v2:
            rag_base = (
                usr_prompts.get("rag_response_synthesis_v2") or PROMPTS["rag_response_synthesis_v2"]
            )
            try:
                sys_prompt = rag_base.format(
                    context_data=context,
                    response_type=query_param.response_type,
                    scope_block=_build_scope_block(context_data, global_config),
                )
            except KeyError:
                # synthesis_v2 does not use {response_type}
                sys_prompt = rag_base.format(
                    context_data=context,
                    scope_block=_build_scope_block(context_data, global_config),
                )
            logger.info("[SynthesisV2] prompt v2 ativo (síntese composta auditável)")
        else:
            rag_base = usr_prompts.get("rag_response") or PROMPTS["rag_response"]
            sys_prompt = rag_base.format(
                context_data=context,
                response_type=query_param.response_type,
                scope_block=_build_scope_block(context_data, global_config),
            )

    # Append quantitative-query disclaimer when relevant.
    # Skip on focused_qa: the engine extractive copies these disclamers
    # literally in the answer instead of interpreting them as instruction.
    if not is_agent_mode and context is not None and not _use_focused_qa:
        _q_lower = query.lower()
        _quant_terms = [
            "quantas",
            "quantos",
            "quanto",
            "contagem",
            "contar",
            "total de",
            "número de",
            "how many",
            "count of",
        ]
        if any(term in _q_lower for term in _quant_terms):
            sys_prompt += (
                "\n\n---AVISO IMPORTANTE SOBRE CONTAGEM---\n"
                "Você está vendo apenas uma AMOSTRA dos documentos do banco "
                "(limitada por tokens). NÃO apresente contagens como exaustivas. "
                "Diga explicitamente: 'Nos documentos que pude analisar, encontrei X menções. "
                "O total real pode ser maior.' Concentre-se em listar os trechos "
                "relevantes encontrados, não em dar uma contagem final definitiva."
            )

        # Append structural-query disclaimer when the user asks for summaries,
        # sections, or document structure that requires full-doc coverage.
        _struct_terms = [
            "resuma",
            "resumo",
            "resumir",
            "seções",
            "secoes",
            "seção",
            "estrutura",
            "índice",
            "indice",
            "sumário",
            "sumario",
            "tópicos",
            "topicos",
            "partes do documento",
            "lista de seções",
            "summarize",
            "sections",
            "outline",
            "table of contents",
        ]
        if any(term in _q_lower for term in _struct_terms):
            sys_prompt += (
                "\n\n---AVISO IMPORTANTE SOBRE COBERTURA PARCIAL---\n"
                "Você está vendo apenas uma AMOSTRA dos trechos do(s) documento(s) "
                "(selecionados por relevância semântica, NÃO o documento inteiro). "
                "REGRAS OBRIGATÓRIAS:\n"
                "1. Liste SOMENTE as seções/tópicos que aparecem EXPLICITAMENTE "
                "nos documentos XML acima.\n"
                "2. NÃO invente, infira ou 'complete' seções que não estejam no contexto.\n"
                "3. Avise o usuário: 'Os trechos abaixo representam uma amostra parcial "
                "do documento. Seções adicionais podem existir.'\n"
                "4. Cada seção mencionada DEVE ter uma citação [id_doc:X|pag:P|ln:L] válida."
            )

    retrieval_info_dict["system_prompt"] = sys_prompt
    retrieval_info_dict["user_query"] = query
    if compression_trace:
        retrieval_info_dict["context_compression"] = compression_trace
    if retrieval_query and retrieval_query != query:
        retrieval_info_dict["retrieval_query"] = retrieval_query
    retrieval_info_dict["history_messages"] = query_param.history_messages
    if "context" not in retrieval_info_dict:
        retrieval_info_dict["context"] = context if context else "Nenhum contexto recuperado."

    yield _as_event({"type": "context", "data": context_data or []})

    # We will yield meta multiple times, the frontend and intermediate stream will merge it
    yield _as_event({"type": "meta", "data": retrieval_info_dict})

    generation_start_time = time.time()
    stream_func = _resolve_stream_func(global_config, use_model_func, llm_kwargs)

    # Safely remove 'model' and 'provider' to avoid conflicting with positional definitions
    safe_kwargs = dict(llm_kwargs)
    safe_kwargs.pop("model", None)
    _llm_provider_raw = safe_kwargs.pop("provider", "")
    # Strip internal routing keys that must never reach the LLM API (except audit keys which are popped by the wrappers)
    for _internal_key in ("vcd_mode", "agent_mode", "namespace"):
        safe_kwargs.pop(_internal_key, None)
    # Re-inject model so stream functions (e.g. openai_complete_stream) can find it
    _resolved_model = global_config.get("llm_model_name", "")
    safe_kwargs["model"] = _resolved_model
    # Strip temperature for models that don't support it (flash-lite, reasoning models)
    _mdl_lw = _resolved_model.lower()
    _temp_restricted = (
        (_mdl_lw.startswith("o") and ("o1" in _mdl_lw or "o3" in _mdl_lw))
        or "reason" in _mdl_lw
        or "think" in _mdl_lw
        or "flash-lite" in _mdl_lw
        or "scout" in _mdl_lw
    )
    if _temp_restricted:
        safe_kwargs.pop("temperature", None)
        safe_kwargs.pop("top_p", None)

    # focused_qa: configurable temperature force (default 0.0). max_tokens
    # depends on extractive_mode: factoid 400 (short answer, home with
    # benchmark template); rich 2048 (inline chat multi-citation).
    # Temperature default=0 eliminates variability between runs (important for
    # Reproductive benchmark). Override via addon_params.eval_temperature.
    if _use_focused_qa and not _temp_restricted:
        _ap_eval = global_config.get("addon_params", {}) or {}
        try:
            _eval_temp = float(_ap_eval.get("eval_temperature", 0.0))
        except Exception:
            _eval_temp = 0.0
        # Clamp to reasonable range.
        _eval_temp = max(0.0, min(2.0, _eval_temp))
        safe_kwargs["temperature"] = _eval_temp
        _extractive_mode = bool(_ap_eval.get("extractive_mode", False))
        if "max_tokens" not in safe_kwargs and "max_completion_tokens" not in safe_kwargs:
            safe_kwargs["max_tokens"] = 400 if _extractive_mode else 2048
        elif _extractive_mode and safe_kwargs.get("max_tokens", 999999) > 600:
            # Faoid mode (benchmark): cap in 400 even if caller passed larger.
            safe_kwargs["max_tokens"] = 400

    # Ensure max_tokens is always set.
    _is_custom = str(_llm_provider_raw).lower() in ("custom", "")
    if "max_tokens" not in safe_kwargs and "max_completion_tokens" not in safe_kwargs:
        safe_kwargs["max_tokens"] = 8192 if _is_custom else 4096

    _need_disable_thinking = True
    if _need_disable_thinking:
        existing_extra = safe_kwargs.pop("extra_body", {}) or {}
        ct_kwargs = existing_extra.get("chat_template_kwargs", {})
        ct_kwargs.setdefault("enable_thinking", False)
        existing_extra["chat_template_kwargs"] = ct_kwargs
        safe_kwargs["extra_body"] = existing_extra

    # “focused_qa: dedicated engine (always ends here without fallback)”
    # WHY NO fallback: stream_func default mounts prompt with TODO
    # the retrieved context (~24k tokens). Models with a small context window
    # (Gemma 16k) pop. As the engine already has internal fallback
    # (`_local_chat` returns ""in error, generating "Not found"),
    # any fault here is safe — we do not need to fall into the verbose path.
    #
    # Real streaming gate (Option A): when `focused_qa_stream_bypass`
    # is in addon_params, skips the entire engine to fall into the path of
    # streaming token-a-token abaixo. Sacrifica Phase 2 (evidence pack),
    # Phase 4 (last-resort) and Phase 5 (multi-candidate judge) in exchange for
    # Real streaming UX as data arrives from LLM.
    _focused_qa_bypass = bool(
        (global_config.get("addon_params", {}) or {}).get("focused_qa_stream_bypass", True)
    )
    if (
        _use_focused_qa
        and not is_agent_mode
        and context_data
        and not query_param.system_prompt
        and not _focused_qa_bypass
    ):
        try:
            from pathyderm.generation.focused_qa_engine import focused_qa_generate

            _ap = global_config.get("addon_params", {}) or {}
            _di_api_key = _ap.get("deepinfra_api_key") or llm_kwargs.get("api_key", "")
            # Phase 1 of the modular plane: stage-structured trace
            _engine_trace: list = []
            _final = await focused_qa_generate(
                use_model_func=use_model_func,
                safe_kwargs=safe_kwargs,
                query=query,
                chunks=context_data,
                api_key=_di_api_key,
                local_url=_ap.get("small_model_local_url") or None,
                local_model=_ap.get("small_model_local_model") or None,
                local_api_key=_ap.get("small_model_local_api_key") or None,
                cross_encoder_model=_ap.get("cross_encoder_model") or None,
                api_reranker_enabled=bool(_ap.get("api_reranker_enabled", True)),
                api_reranker_model=str(_ap.get("api_reranker_model") or "Qwen/Qwen3-Reranker-4B"),
                api_reranker_base_url=_ap.get("api_reranker_base_url") or None,
                api_reranker_api_key=_ap.get("api_reranker_api_key"),
                rerank_chunks_enabled=bool(_ap.get("rerank_chunks_enabled", True)),
                eval_temperature=float(_ap.get("eval_temperature", 0.0) or 0.0),
                rerank_pool_k=int(_ap["rerank_pool_k"]),  # required, validado em rag_manager
                top_n_chunks=int(_ap["final_context_k"]),  # required, validado em rag_manager
                max_chars_per_chunk=int(_ap.get("max_chars_per_chunk", 4000)),
                rrf_k=int(_ap.get("rrf_k", 60)),
                extractive_mode=bool(_ap.get("extractive_mode", False)),
                trace_collector=_engine_trace,
                pathrag_context_str=context,
                char_budget=int(
                    _ap.get("char_budget")
                    or int(_ap["final_context_k"]) * int(_ap.get("max_chars_per_chunk", 4000))
                ),
            )
            # Expose trace on retrieval_info_dict to be persisted by the caller.
            retrieval_info_dict["focused_qa_trace"] = _engine_trace
        except Exception as _sme_err:
            logger.warning(f"[FocusedQA] engine error: {_sme_err}")
            _final = "Não encontrado nos documentos."

        # Ensures non-empty response
        if not _final or not _final.strip():
            _final = "Não encontrado nos documentos."

        yield _as_event({"type": "token", "content": _final})
        step_timings["Geração de Resposta"] = round(time.time() - generation_start_time, 2)
        step_timings["Tempo Total"] = round(time.time() - total_start_time, 2)
        retrieval_info_dict["step_timings"] = step_timings
        retrieval_info_dict["qa_engine"] = "focused_extractive"
        yield _as_event({"type": "meta", "data": retrieval_info_dict})
        return

    # Synthesis v2 active → solves quotes [N:"span"] after complete response
    _apply_citation_resolver = bool(
        (global_config or {}).get("addon_params", {}).get("use_synthesis_v2", False)
    )

    def _maybe_resolve_citations(text: str) -> str:
        """Post-process response: replaces [N:"span"] with id_doc + textual ID."""
        if not _apply_citation_resolver or not text or not context_data:
            return text
        try:
            from pathyderm.generation.citation_resolver import resolve_citations

            _fuzzy = float(
                (global_config or {}).get("addon_params", {}).get("citation_fuzzy_threshold", 0.9)
            )
            resolved, report = resolve_citations(text, chunks=context_data, fuzzy_threshold=_fuzzy)
            retrieval_info_dict["citation_report"] = report
            return resolved
        except Exception as e:
            logger.warning(f"[CitationResolver] falhou (non-fatal): {type(e).__name__}: {e}")
            return text

    try:
        if stream_func is None:
            response = await use_model_func(
                query,
                system_prompt=sys_prompt,
                history_messages=query_param.history_messages,
                **safe_kwargs,
            )
            response = _maybe_resolve_citations(response)
            yield _as_event({"type": "token", "content": response})
            step_timings["Geração de Resposta"] = round(time.time() - generation_start_time, 2)
            step_timings["Tempo Total"] = round(time.time() - total_start_time, 2)
            retrieval_info_dict["step_timings"] = step_timings
            yield _as_event({"type": "meta", "data": retrieval_info_dict})
            return

        # --- Native Reasoning Filter ---
        # Models with native reasoning (Gemini 2.5, DeepSeek-R1, Qwen, etc.)
        # emit <think>...</think> markers via openai_complete_stream.
        # We intercept these and route reasoning chunks to a `thinking`
        # event so the UI shows them as a collapsible thinking indicator,
        # NOT as visible answer text. Only actual answer content (after
        # </think>) is emitted as `token` events.
        #
        # FALLBACK: If the model produces ONLY reasoning with zero content
        # (common with small local models like Qwen 0.8B), we use the
        # reasoning text AS the response to avoid blank answers.
        _in_reasoning = False
        _reasoning_buf: list[str] = []
        _reasoning_step_emitted = False
        _has_content_tokens = False
        # Synthesis v2: buffer tokens for post-stream resolution.
        # Only activates if `use_synthesis_v2` flag is True; otherwise streaming
        # normal token-a-token without change.
        _content_buffer: list[str] = [] if _apply_citation_resolver else []
        _buffer_for_resolver = _apply_citation_resolver

        async for token in stream_func(
            query,
            system_prompt=sys_prompt,
            history_messages=query_param.history_messages,
            **safe_kwargs,
        ):
            # Detect <think> / </think> boundaries
            if token.strip() == "<think>" or token.strip().startswith("<think>"):
                _in_reasoning = True
                # Emit an in_progress thinking step
                if not _reasoning_step_emitted:
                    yield _as_event(
                        {
                            "type": "thinking",
                            "step": {
                                "id": "llm_reasoning",
                                "type": "reasoning",
                                "title": "Raciocínio do modelo",
                                "status": "in_progress",
                                "items": [],
                            },
                        }
                    )
                    _reasoning_step_emitted = True
                continue

            if _in_reasoning:
                if "</think>" in token:
                    # End of reasoning block
                    _in_reasoning = False
                    # Emit final thinking step with accumulated reasoning
                    summary = "".join(_reasoning_buf).strip()
                    # Truncate for UI display (reasoning can be very large)
                    if len(summary) > 500:
                        summary = summary[:500] + "…"
                    yield _as_event(
                        {
                            "type": "thinking",
                            "step": {
                                "id": "llm_reasoning",
                                "type": "reasoning",
                                "title": "Raciocínio do modelo",
                                "status": "completed",
                                "items": [summary] if summary else [],
                            },
                        }
                    )
                    # Emit any content AFTER </think> on the same token
                    after = token.split("</think>", 1)[1]
                    if after and after.strip():
                        _has_content_tokens = True
                        if _buffer_for_resolver:
                            _content_buffer.append(after)
                        else:
                            yield _as_event({"type": "token", "content": after})
                    # Keep _reasoning_buf intact for fallback check later
                else:
                    # Accumulate reasoning (don't yield as token)
                    _reasoning_buf.append(token)
                continue

            _has_content_tokens = True
            if _buffer_for_resolver:
                _content_buffer.append(token)
            else:
                yield _as_event({"type": "token", "content": token})

        # FALLBACK: reasoning-only — with enable_thinking=false this should not happen.
        # If it does, emit cleaned text as-is (model genuinely failed).
        if _reasoning_step_emitted and not _has_content_tokens and _reasoning_buf:
            full_reasoning = "".join(_reasoning_buf).strip()
            if full_reasoning:
                clean = re.sub(r"</?think>", "", full_reasoning).strip()
                logger.warning(
                    f"Model produced only reasoning ({len(full_reasoning)} chars) "
                    f"with zero content tokens despite enable_thinking=false."
                )
                if _buffer_for_resolver:
                    _content_buffer.append(clean)
                else:
                    yield _as_event({"type": "token", "content": clean})

        # Buffered flush: applies citation_resolver and emits final single token
        if _buffer_for_resolver and _content_buffer:
            full_response = "".join(_content_buffer)
            resolved = _maybe_resolve_citations(full_response)
            yield _as_event({"type": "token", "content": resolved})

        step_timings["Geração de Resposta"] = round(time.time() - generation_start_time, 2)
        step_timings["Tempo Total"] = round(time.time() - total_start_time, 2)
        retrieval_info_dict["step_timings"] = step_timings
        yield _as_event({"type": "meta", "data": retrieval_info_dict})
    except Exception as e:
        logger.error(f"Error in kg_query_stream: {e}", exc_info=True)
        yield _as_event({"type": "error", "content": str(e)})

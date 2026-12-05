import json
import logging
import os
from collections.abc import AsyncGenerator
from typing import Any

from pathyderm.agents.dispatcher import run_and_format_tool
from pathyderm.agents.utils import (
    _INVERSE_TOOL_MAP,
    _TOOL_CALL_PATTERN,
    _extract_inline_citation_tokens,
    _friendly,
    _resolve_evidence_ids,
    _summarize_submit_payload,
)
from pathyderm.agents.worker import run_worker_agent
from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
    summarize_registry,
    summarize_source_item,
)
from pathyderm.lib.utils import logger

# Dedicated Logger Configuration for the Agent in File
agent_logger = logging.getLogger("PathRAG_Agent")
agent_logger.setLevel(logging.DEBUG)
agent_logger.propagate = False  # Avoid duplicates in the default console if not wanted

os.makedirs(os.path.join(os.getcwd(), "logs"), exist_ok=True)
log_path = os.path.join(os.getcwd(), "logs", "pathrag_agent.log")
if not agent_logger.handlers:
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    fh.setFormatter(formatter)
    agent_logger.addHandler(fh)

from .agent_tools import AGENT_TOOLS_SCHEMA  # noqa: E402 - after agent log handler setup

_INVERSE_TOOL_MAP.update(
    {
        "pesquisa semântica": "pathrag_search",
        "busca vetorial": "rag_search",
        "pesquisa estruturada": "pathrag_search",
        "pesquisa rápida": "rag_search",
        "enviar resposta": "submit_answer",
        "submeter resposta": "submit_answer",
        "delegação de sub-agente": "spawn_worker",
        "delegar": "spawn_worker",
        "consulta direta": "sql_query",
        "consulta sql": "sql_query",
        "leitura completa": "read_document",
        "mapeamento do repositório": "list_documents",
        "busca exata": "keyword_search",
        "scan refinado": "grep_search_db",
        "inspeção minuciosa": "read_chunk_detail",
        "mapeamento de índice": "locate_section",
        "navegação topológica": "inspect_document",
        "refinamento semântico": "distill_context",
        "registro de fatos": "record_findings",
        "responder": "submit_answer",
        "resposta final": "submit_answer",
    }
)


# Tools PRESERVED implicitly:
#   submit_answer, spawn_worker, submit_worker, distill_context


# [Slice 11] generate_preflight_toc migrated to preflight.py (budget-aware version)


async def agent_query_stream(
    query: str,
    rag_instance: Any,
    global_config: dict,
    thread_uuid: str,
    namespace: str,
    max_iterations: int = 5,
    history_messages: list | None = None,
) -> AsyncGenerator[str, None]:
    """
    Agentic RAG Engine (Iterative and Autonomous).
    Replaces the previous monolithic pipeline with a loop where the LLM
    decides which tools to use until it is confident enough to submit the answer.
    """
    # Audit context injection in global_config — read by llm_caller to
    # capture response.usage to persist TokenLog linked to thread_uuid.
    # (Without this, TokenLog gets thread_uuid=None and the harness can't
    # add tokens per question.)
    global_config["_thread_uuid_for_audit"] = thread_uuid
    _folder_id_audit = None
    try:
        _folder_id_audit = (
            int((global_config.get("llm_model_kwargs") or {}).get("folder_id"))
            if (global_config.get("llm_model_kwargs") or {}).get("folder_id") is not None
            else None
        )
    except (TypeError, ValueError):
        _folder_id_audit = None
    global_config["_folder_id_for_audit"] = _folder_id_audit

    # [Slice 12] Bootstrap extracted for orchestrator/session_bootstrap.py
    from pathyderm.agents.session_bootstrap import BootstrapResult, bootstrap_agent_session

    _bootstrap_result = None
    async for _item in bootstrap_agent_session(
        query=query,
        rag_instance=rag_instance,
        global_config=global_config,
        thread_uuid=thread_uuid,
        namespace=namespace,
        max_iterations=max_iterations,
        history_messages=history_messages,
    ):
        if isinstance(_item, BootstrapResult):
            _bootstrap_result = _item
        else:
            yield _item  # NDJSON thinking steps

    if _bootstrap_result is None:
        yield json.dumps({"type": "error", "content": "Bootstrap failed critically."}) + "\n"
        return

    # Unpack BootstrapResult into local scope
    total_start_time = _bootstrap_result.total_start_time
    profiler_timeline = _bootstrap_result.profiler_timeline
    profiler_totals = _bootstrap_result.profiler_totals
    _prof_start = _bootstrap_result.prof_start
    _prof_end = _bootstrap_result.prof_end
    memory = _bootstrap_result.memory
    _session_persistence = _bootstrap_result.session_persistence
    _event_bus = _bootstrap_result.event_bus
    _workspace_display_name = _bootstrap_result.workspace_display_name
    _config_resolver = _bootstrap_result.config_resolver
    provider = _bootstrap_result.provider
    model_name = _bootstrap_result.model_name
    api_key_val = _bootstrap_result.api_key_val
    client = _bootstrap_result.client
    system_prompt = _bootstrap_result.system_prompt
    query = _bootstrap_result.query
    _skill_filtered_tools = _bootstrap_result.skill_filtered_tools
    iteration = _bootstrap_result.iteration
    messages = _bootstrap_result.messages
    final_answer = _bootstrap_result.final_answer
    final_citations = _bootstrap_result.final_citations
    final_confidence = _bootstrap_result.final_confidence
    _execution_plan = _bootstrap_result.execution_plan
    _current_step_index = _bootstrap_result.current_step_index
    _transition_reason = _bootstrap_result.transition_reason
    _max_output_recovery_count = _bootstrap_result.max_output_recovery_count
    _MAX_OUTPUT_RECOVERY_LIMIT = _bootstrap_result.MAX_OUTPUT_RECOVERY_LIMIT
    temp_model_func = _bootstrap_result.temp_model_func
    fast_model_func = _bootstrap_result.fast_model_func
    _build_completion_args = _bootstrap_result.build_completion_args
    _resolve_worker_config = _bootstrap_result.resolve_worker_config
    _get_search_worker_model = _bootstrap_result.get_search_worker_model
    effective_max_iterations = _bootstrap_result.effective_max_iterations

    try:
        import time as _ae_time

        _ae_t0 = _ae_time.time()
        # Track turn separation index so as not to lose/cut memory tools
        last_turn_idx = len(messages)

        # [Slice 36] Tool Tier: classifies the complexity of the query and starts the tier.
        # The main loop updates `_current_tool_tier` via escalate_tier_if_needed
        # (iter ≥3 without facts → rises; LLM asked for top tier tool → rises).
        from pathyderm.agents.tool_tier import (
            classify_tool_tier,
            downgrade_if_small_model,
            escalate_tier_if_needed,
        )

        _initial_tool_tier = classify_tool_tier(query)
        _current_tool_tier = downgrade_if_small_model(
            _initial_tool_tier,
            provider,
            model_name,
            float(global_config.get("_est_params_b", 0) or 0),
        )
        agent_logger.info(
            f"[ToolTier] Query classified as '{_initial_tool_tier}' "
            f"(after small-model downgrade: '{_current_tool_tier}')"
        )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {"id": "agent_boot", "type": "reasoning", "status": "completed"},
                }
            )
            + "\n"
        )

        while iteration < effective_max_iterations:
            iteration += 1
            _ae_iter_start = _ae_time.time()
            has_spawn_worker = False  # Reset per iteration; set to True in tool execution block
            if _transition_reason:
                agent_logger.info(f"[State] Previous transition: {_transition_reason}")
            agent_logger.info(
                f"[LOOP DEBUG] iteration={iteration}, effective_max={effective_max_iterations}, max_param={max_iterations}"
            )

            # --- TELEMETRY: Register iteration ---
            try:
                from pathyderm.observability.otel import record_iteration

                record_iteration(namespace)
            except Exception:
                pass

            # [Slice 15] L2 Scratchpad Merge extracted for orchestrator/l2_merge.py
            from pathyderm.agents.l2_merge import execute_l2_merge

            async for _l2_evt in execute_l2_merge(
                iteration=iteration,
                messages=messages,
                last_turn_idx=last_turn_idx,
                memory=memory,
                prof_start=_prof_start,
                prof_end=_prof_end,
            ):
                yield _l2_evt

            scratchpad_summary = memory.get_scratchpad_summary()
            todos_summary = memory.get_todos_summary()

            # [Slice 16] Prompt cache + frame anchor extracted for orchestrator/prompt_builder.py
            from pathyderm.agents.prompt_builder import build_dynamic_suffix

            _dynamic_suffix = build_dynamic_suffix(
                query=query,
                scratchpad_summary=scratchpad_summary,
                todos_summary=todos_summary,
                memory=memory,
                execution_plan=_execution_plan,
                current_step_index=_current_step_index,
            )
            # The original system_prompt (fix) is preserved; only the dynamic suffix changes
            messages[0]["content"] = system_prompt + _dynamic_suffix

            _iter_facts = len(memory.scratchpad.get("discovered_facts", []))
            _iter_ids = len(memory.scratchpad.get("valid_document_ids", []))
            _iter_items = []
            _iter_items.append("Processing model response...")
            yield (
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"agent_iter_{iteration}",
                            "type": "reasoning",
                            "title": f"Reasoning — step {iteration}",
                            "status": "in_progress",
                            "items": _iter_items,
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

            # Main call with tools
            logger.info(f"RAG Agent Iteration {iteration}. Model: {model_name}")
            agent_logger.info(f"=== STARTING ITERATION {iteration} ===")
            agent_logger.debug(f"Current system with L2 injected: {messages[0]['content'][:300]}")
            agent_logger.debug("Fetching LLM response...")

            # --- AUTO-COMPACTION & OVERFLOW GUARD ---
            from pathyderm.agents.context_manager import manage_overflow

            messages, last_turn_idx = manage_overflow(messages, model_name, provider)

            # --- TodoWrite: Passive Reminder (Disabled) ---
            # For Architecture 10 to focus on speed, we removed the passive task reminders.
            memory.turns_since_todo_write += 1

            # [Slice 36] Tool Tier scaling BEFORE the selection (legacy_v1:3549-3616).
            # Scale when no progress or when LLM asked for superior tool.
            _facts_count = len(memory.scratchpad.get("discovered_facts", []))
            _last_attempt = memory.scratchpad.pop("_last_tool_attempt", None)
            _current_tool_tier = escalate_tier_if_needed(
                _current_tool_tier, iteration, _facts_count, _last_attempt
            )

            # [Slice 17] Tool selection + shield extracted for orchestrator/tool_selector.py
            from pathyderm.agents.tool_selector import select_tools_and_choice

            _disabled_tools = global_config.get("advanced_config", {}).get("disabled_tools", [])
            if "web_fetch" in _disabled_tools:
                _web_fetch_schema = None
            else:
                from pathyderm.agents.agent_tools import WEB_FETCH_SCHEMA

                _web_fetch_schema = WEB_FETCH_SCHEMA
            active_tools, tool_choice = select_tools_and_choice(
                iteration=iteration,
                max_iterations=max_iterations,
                memory=memory,
                global_config=global_config,
                skill_filtered_tools=_skill_filtered_tools,
                agent_tools_schema=AGENT_TOOLS_SCHEMA,
                web_fetch_schema=_web_fetch_schema,
                messages=messages,
                current_tool_tier=_current_tool_tier,
            )

            # [Slice 36] Dynamic Tool Guides — replaces [[DYNAMIC_TOOL_GUIDES_PLACEHOLDER]]
            # in the system prompt with the guides of the ACTIVE tools. Without this the placeholder stays
            # literal and the LLM receives instructions for tools it cannot call (hallucination).
            from pathyderm.agents.tool_tier import inject_dynamic_tool_guides

            _active_names = {t["function"]["name"] for t in active_tools}
            messages[0]["content"] = inject_dynamic_tool_guides(
                messages[0]["content"], _active_names
            )

            # [Slice 38] Exploratory Drift Detection (legacy_v1:3501-3544).
            # Structural circuit-breaker: iter N/2 with 0 facts → injects nudge
            # with factual status (attempted tools, extracted facts).
            from pathyderm.agents.drift_detector import maybe_inject_drift_nudge

            maybe_inject_drift_nudge(
                iteration=iteration,
                max_iterations=max_iterations,
                memory=memory,
                messages=messages,
                query=query,
            )

            # [Slice 19] LLM pre-call trace + profiler span + completion_args extracted for orchestrator/llm_pre_call.py
            from pathyderm.agents.llm_pre_call import emit_llm_pre_call

            _pre_out: dict = {}
            async for _pre_chunk in emit_llm_pre_call(
                iteration=iteration,
                max_iterations=max_iterations,
                model_name=model_name,
                system_prompt=system_prompt,
                messages=messages,
                tool_choice=tool_choice,
                prof_start=_prof_start,
                build_completion_args_fn=_build_completion_args,
                out=_pre_out,
            ):
                yield _pre_chunk
            _sp_llm = _pre_out["sp_llm"]
            _completion_args = _pre_out["completion_args"]
            _llm_start_time = _pre_out["llm_start_time"]

            # [Slice 26] LLM inference + action state machine extracted for orchestrator/llm_dispatch.py
            # (Classified recovery error — 429/503 backoff, overflow auto-compact, temp/tool_choice downgrade —
            #  is implemented in llm_caller; the dispatcher only translates the Chunk→action protocol.)
            from pathyderm.agents.llm_dispatch import run_llm_dispatch

            _ld_out: dict = {}
            async for _ld_chunk in run_llm_dispatch(
                client=client,
                messages=messages,
                active_tools=active_tools,
                tool_choice=tool_choice,
                completion_args=_completion_args,
                iteration=iteration,
                model_name=model_name,
                provider=provider,
                memory=memory,
                rag_instance=rag_instance,
                global_config=global_config,
                namespace=namespace,
                query=query,
                api_key_val=api_key_val,
                llm_start_time=_llm_start_time,
                prof_llm_state=_sp_llm,
                profiler_timeline=profiler_timeline,
                profiler_totals=profiler_totals,
                max_output_recovery_count=_max_output_recovery_count,
                max_iterations=max_iterations,
                effective_max_iterations=effective_max_iterations,
                build_completion_args_fn=_build_completion_args,
                worker_model=_get_search_worker_model(),
                transition_reason=_transition_reason,
                out=_ld_out,
            ):
                yield _ld_chunk
            messages = _ld_out["messages"]
            _max_output_recovery_count = _ld_out["max_output_recovery_count"]
            _transition_reason = _ld_out["transition_reason"]
            tool_calls = _ld_out["tool_calls"]

            if _ld_out["action"] == "continue":
                # [Slice 40] If semantic doom detected, graceful force exit
                if memory.scratchpad.pop("_semantic_doom_break", False):
                    agent_logger.error(
                        f"[SemanticDoom] Iteration {iteration}: mental loop confirmed. "
                        f"Exiting the action loop with an empty answer — recovery handler "
                        f"will generate an honest abstention instead of continuing to hallucinate."
                    )
                    memory.scratchpad["_abstain_reason"] = "semantic_doom_loop"
                    final_answer = ""
                    final_citations = []
                    final_confidence = 0.0
                    break
                continue
            if _ld_out["action"] == "break":
                final_answer = _ld_out["final_answer"]
                final_citations = _ld_out["final_citations"]
                final_confidence = _ld_out["final_confidence"]
                break
            tool_results_list = []
            submit_answer_found = False

            # [Slice 25] Tool call loop dispatcher (parse, dedup, trace, submit detect) extracted for orchestrator/tool_call_dispatcher.py
            from pathyderm.agents.tool_call_dispatcher import dispatch_tool_calls

            _tcd_out: dict = {}
            async for _tcd_chunk in dispatch_tool_calls(
                tool_calls=tool_calls,
                memory=memory,
                iteration=iteration,
                tool_results_list=tool_results_list,
                friendly=_friendly,
                log_citation_event=log_citation_event,
                summarize_registry=summarize_registry,
                summarize_submit_payload=_summarize_submit_payload,
                out=_tcd_out,
                retrieval_top_k=global_config.get("retrieval_top_k", 15),
            ):
                yield _tcd_chunk
            submit_tc_info = _tcd_out["submit_tc_info"]
            tasks = _tcd_out["tasks"]

            if submit_tc_info:
                # [Slice 24] Submit answer pipeline (Devil's Advocate, L3, sanitize, validate, L4, confidence gate, sync) extracted for orchestrator/submit_pipeline.py
                from pathyderm.generation.submit_pipeline import run_submit_pipeline

                _sp_out: dict = {}
                async for _sp_chunk in run_submit_pipeline(
                    submit_tc_info=submit_tc_info,
                    memory=memory,
                    global_config=global_config,
                    iteration=iteration,
                    effective_max_iterations=effective_max_iterations,
                    max_iterations=max_iterations,
                    messages=messages,
                    tool_results_list=tool_results_list,
                    temp_model_func=temp_model_func,
                    original_query=query,
                    transition_reason=_transition_reason,
                    log_citation_event=log_citation_event,
                    extract_inline_citation_tokens=_extract_inline_citation_tokens,
                    out=_sp_out,
                ):
                    yield _sp_chunk
                final_answer = _sp_out["final_answer"]
                final_citations = _sp_out["final_citations"]
                final_confidence = _sp_out["final_confidence"]
                submit_answer_found = _sp_out["submit_answer_found"]
                _transition_reason = _sp_out["transition_reason"]

            if not submit_answer_found and tasks:
                # [Slice 23] Parallel tool execution + worker_queue streaming extracted for orchestrator/parallel_executor.py
                from pathyderm.agents.parallel_executor import execute_tasks_parallel

                _pe_out: dict = {}
                async for _pe_chunk in execute_tasks_parallel(
                    tasks=tasks,
                    memory=memory,
                    rag_instance=rag_instance,
                    namespace=namespace,
                    global_config=global_config,
                    iteration=iteration,
                    query=query,
                    effective_max_iterations=effective_max_iterations,
                    client=client,
                    prof_start=_prof_start,
                    prof_end=_prof_end,
                    friendly=_friendly,
                    event_bus=_event_bus,
                    resolve_worker_config=_resolve_worker_config,
                    fast_model_func=fast_model_func,
                    build_completion_args=_build_completion_args,
                    run_worker_agent=run_worker_agent,
                    get_search_worker_model=_get_search_worker_model,
                    run_and_format_tool=run_and_format_tool,
                    out=_pe_out,
                ):
                    yield _pe_chunk
                gathered_results = _pe_out["gathered_results"]

                # [Slice 22] Tool results processing extracted for orchestrator/tool_results_processor.py
                from pathyderm.agents.tool_results_processor import process_tool_results

                _trp_out: dict = {}
                async for _trp_chunk in process_tool_results(
                    gathered_results=gathered_results,
                    memory=memory,
                    tool_results_list=tool_results_list,
                    execution_plan=_execution_plan,
                    current_step_index=_current_step_index,
                    iteration=iteration,
                    friendly=_friendly,
                    out=_trp_out,
                ):
                    yield _trp_chunk
                has_spawn_worker = _trp_out["has_spawn_worker"]
                _current_step_index = _trp_out["current_step_index"]
                if _trp_out["should_break"]:
                    break  # Fall through to forced submit_answer

            if submit_answer_found:
                # [Slice 21] Submit success finalizer extracted for orchestrator/submit_success.py
                from pathyderm.generation.submit_success import finalize_submit_success

                await finalize_submit_success(
                    final_answer=final_answer or "",
                    final_citations=final_citations,
                    final_confidence=final_confidence,
                    memory=memory,
                    event_bus=_event_bus,
                    session_persistence=_session_persistence,
                    thread_uuid=thread_uuid,
                    namespace=namespace,
                )
                break

            # [Slice 37] Auto-Fact Extraction (legacy_v1:5995-6049).
            # O(n) scan of tool_results_list to promote lines relevant to the
            # query into discovered_facts, with no LLM cost. Critical for small
            # models that often forget to call record_findings.
            if tool_results_list and not submit_answer_found:
                from pathyderm.agents.auto_fact_extractor import (
                    extract_auto_facts_from_tool_results,
                )

                extract_auto_facts_from_tool_results(tool_results_list, query, memory)

            # [Slice 18] Iteration wrap-up extracted for orchestrator/iteration_wrapup.py
            # [Slice 27] Force submit guard consolidated in the same module (try_force_submit).
            from pathyderm.agents.iteration_wrapup import (
                maybe_extend_max_iterations,
                persist_iteration_checkpoint,
                try_force_submit,
            )

            await persist_iteration_checkpoint(
                session_persistence=_session_persistence,
                thread_uuid=thread_uuid,
                namespace=namespace,
                query=query,
                memory=memory,
                iteration=iteration,
            )
            effective_max_iterations = maybe_extend_max_iterations(
                has_spawn_worker=has_spawn_worker,
                iteration=iteration,
                effective_max_iterations=effective_max_iterations,
                max_iterations=max_iterations,
            )

            if try_force_submit(
                iteration=iteration,
                max_iterations=max_iterations,
                submit_answer_found=submit_answer_found,
                messages=messages,
                tool_results_list=tool_results_list,
            ):
                _transition_reason = "forced_submit_max_iterations"
                continue

            # Append tool results
            messages.extend(tool_results_list)

            # Timing per iteration
            _ae_iter_elapsed = _ae_time.time() - _ae_iter_start
            agent_logger.info(
                f"[Agent Loop] Iteration {iteration}/{effective_max_iterations} completed in {_ae_iter_elapsed:.2f}s"
            )

        # [Slice 14] Post-loop extracted for orchestrator/post_loop.py
        from pathyderm.agents.post_loop import PostLoopContext, execute_post_loop

        _post_ctx = PostLoopContext(
            final_answer=final_answer,
            final_citations=final_citations,
            final_confidence=final_confidence,
            iteration=iteration,
            effective_max_iterations=effective_max_iterations,
            messages=messages,
            corrections=False,  # Initially no fixes
            client=client,
            memory=memory,
            rag_instance=rag_instance,
            model_name=model_name,
            query=query,
            namespace=namespace,
            thread_uuid=thread_uuid,
            _ae_time=_ae_time,
            _ae_t0=_ae_t0,
            total_start_time=total_start_time,
            profiler_timeline=profiler_timeline,
            profiler_totals=profiler_totals,
            _prof_start=_prof_start,
            _prof_end=_prof_end,
            _build_completion_args=_build_completion_args,
            session_persistence=_session_persistence,
            event_bus=_event_bus,
            _TOOL_CALL_PATTERN=_TOOL_CALL_PATTERN,
            _resolve_evidence_ids=_resolve_evidence_ids,
            log_citation_event=log_citation_event,
            summarize_registry=summarize_registry,
            summarize_source_item=summarize_source_item,
            abstain_reason=memory.scratchpad.pop("_abstain_reason", None),
            global_config=global_config,
        )

        async for _post_chunk in execute_post_loop(_post_ctx):
            yield _post_chunk

    except Exception as e:
        logger.error(f"Agent engine failed critically: {e}", exc_info=True)
        # --- EVENT BUS: Emit session_end even on error ---
        if _event_bus:
            _event_bus.emit(
                "session_end",
                {"thread_uuid": thread_uuid, "status": "error", "error": str(e)},
            )
        err_str = str(e)
        if "<html" in err_str.lower():
            err_str = "Provider error (Gateway/Timeout): The LLM API returned a 5XX (HTML) error on the server. The provider may be unstable or the payload exceeded the processing limit."
        yield (
            json.dumps(
                {"type": "error", "content": f"The Agent failed: {err_str}"},
                ensure_ascii=False,
            )
            + "\n"
        )

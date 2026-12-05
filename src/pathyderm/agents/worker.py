import asyncio
import json
import time

from pathyderm.agents.utils import (
    _friendly,
)
from pathyderm.lib.utils import logger as agent_logger


# --- INITIATION: Worker Agent (Sub-Iterative Agent / Layer 2) ---
async def run_worker_agent(
    task: str,
    allowed_tools: list,
    max_iterations: int = 4,
    stream_callback=None,
    role: str = "extractor",
    prefetch_doc_ids: list | None = None,
    recursion_depth: int = 1,
    # --- Injected ---
    global_config: dict = None,
    memory=None,
    rag_instance=None,
    namespace: str = "",
    _resolve_worker_config=None,
    fast_model_func=None,
    _prof_start=None,
    _prof_end=None,
    _build_completion_args=None,
    query: str = "",
):
    """
    Run an agentic mini-loop focused on the task using a cheap model.
    The Worker only gets the authorized tools and does at most N iterations.
    """
    # [Aleph Pattern] max_depth constraint. Prevents the Worker from spawning infinite Workers.
    if recursion_depth >= 2 and "spawn_worker" in allowed_tools:
        allowed_tools.remove("spawn_worker")
        agent_logger.info(
            f"[RLM] spawn_worker removed from secondary Worker (Depth: {recursion_depth}) to prevent infinite recursion."
        )

    worker_client, worker_model = _resolve_worker_config("worker")

    from pathyderm.lib.prompts import SYSTEM_PROMPTS_REGISTRY

    user_prompts = global_config.get("system_prompts", {})

    # Load custom roles or fallback
    base_role = user_prompts.get(
        f"WORKER_{role.upper()}",
        SYSTEM_PROMPTS_REGISTRY.get(
            f"WORKER_{role.upper()}", SYSTEM_PROMPTS_REGISTRY["WORKER_EXTRACTOR"]
        ),
    )

    # Load worker base directives
    base_directives = user_prompts.get(
        "WORKER_BASE_DIRECTIVES", SYSTEM_PROMPTS_REGISTRY["WORKER_BASE_DIRECTIVES"]
    )

    worker_sys = f"{base_role}\n\n{base_directives}"

    # The Worker starts with the parent inventory + the main task
    # Select and mount schema from allowed tools
    from pathyderm.agents.agent_tools import AGENT_TOOLS_SCHEMA

    if not allowed_tools:
        allowed_tools = [
            "read_chunk_detail",
            "grep_search_db",
            "keyword_search",
            "inspect_document",
            "read_document",
            "list_documents",
        ]

    # [Slice 32] Parallel prefetch of docs (document_ids → BD gather before LLM) in worker_prefetch.py
    from pathyderm.agents.worker_prefetch import prefetch_worker_documents

    _prefetch_ctx, allowed_tools = await prefetch_worker_documents(
        prefetch_doc_ids=prefetch_doc_ids or [],
        allowed_tools=allowed_tools,
        rag_instance=rag_instance,
        memory=memory,
    )

    # Mount task message (with or without built-in prefetch)
    if _prefetch_ctx:
        task_content = (
            f"TASK TO EXECUTE:\n{task}\n\n"
            f"PRE-LOADED DOCUMENTS (already read from the database for you — you do NOT need to call read_document):\n\n"
            f"{_prefetch_ctx}\n\n"
            f"Analyze the content above and submit the result via submit_worker."
        )
    else:
        task_content = f"TASK TO EXECUTE:\n{task}"

    w_messages = [
        {"role": "system", "content": worker_sys},
        {"role": "user", "content": task_content},
    ]

    worker_schema = [t for t in AGENT_TOOLS_SCHEMA if t["function"]["name"] in allowed_tools]

    # Force submit_worker tool to end the worker loop
    worker_schema.append(
        {
            "type": "function",
            "function": {
                "name": "submit_worker",
                "description": "Finish your loop and deliver THE MOST COMPLETE RESULT you found or a clear FAILURE to the Parent Orchestrator.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "final_summary": {
                            "type": "string",
                            "description": "A textual report in topics (using bullets) with all the important facts discovered. Only report the facts with MANDATORY citation markers in the format [EX], where X is the ID read in the context. Do not justify your steps.",
                        }
                    },
                    "required": [],
                },
            },
        }
    )

    agent_logger.info(f"Sub-Agent Activated ({worker_model}). Focusing on '{task[:80]}'...")
    import uuid as _uid

    _w_spawn_id = f"worker_spawn_{_uid.uuid4().hex[:6]}"
    if stream_callback:
        short_task = task[:60] + "..." if len(task) > 60 else task
        await stream_callback(
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": _w_spawn_id,
                        "type": "reasoning",
                        "title": f"Sub-Agent focusing on: {short_task}",
                        "status": "in_progress",
                        "agent": "Sub-Agent",
                        "depth": 1,
                        "input": {
                            "task": task,
                            "prefetched_documents": prefetch_doc_ids if prefetch_doc_ids else [],
                            "context": _prefetch_ctx[:80000]
                            if _prefetch_ctx
                            else "No pre-loaded documents.",
                        },
                        "items": [],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

    w_res_summary = "FAILURE: No conclusion submitted."
    _worker_t0 = time.time()

    # --- ADAPTIVE RESILIENCE (Claude Code + tool-call agent patterns) ---
    # Track per-tool empty result counts for Recovery Nudge + Schema Pruning
    _tool_empty_counts: dict[str, int] = {}  # tool_name → consecutive empty count
    _tool_findings: list[str] = []  # Track non-empty results for forced submit summary
    _pruned_tools: set[str] = set()  # Tools removed from schema after repeated failures
    _tool_call_fingerprints: list[
        str
    ] = []  # MD5 hashes of (tool_name, args) for doom loop detection

    for w_it in range(max_iterations):
        try:
            _w_iter_t = time.time()
            agent_logger.info(
                f"[Worker] === Iteration {w_it + 1}/{max_iterations} === (role={role}, model={worker_model})"
            )
            _sp_wllm = _prof_start(
                f"Worker LLM Call (iter {w_it + 1})",
                f"Sub-Agent ({worker_model})",
                "worker_llm_call",
                f"task={task[:100]}",
            )
            _sp_wllm["system_prompt"] = worker_sys[:500]
            _sp_wllm["user_prompt"] = (
                w_messages[-1].get("content", str(w_messages[-1]))[:500]
                if isinstance(w_messages[-1], dict)
                else str(w_messages[-1])[:500]
            )

            # GUARD: On last iteration, force submit_worker only
            # Prevents the model from wasting the final turn on another tool call
            # that will never be processed. (OpenManus: code manages state, not LLM)
            _effective_schema = worker_schema
            if w_it == max_iterations - 1:
                agent_logger.info(
                    f"[Worker] LAST ITERATION ({w_it + 1}/{max_iterations}) — "
                    f"forcing submit_worker-only schema"
                )
                _effective_schema = [
                    t for t in worker_schema if t["function"]["name"] == "submit_worker"
                ]
                # Inject a hint with findings summary for the model
                _findings_hint = ""
                if _tool_findings:
                    _findings_preview = "\n".join(_tool_findings[-5:])
                    _findings_hint = f"\n\nRESULTS YOU HAVE ALREADY FOUND:\n{_findings_preview}\n\nSubmit these findings now."
                w_messages.append(
                    {
                        "role": "user",
                        "content": f"⚠️ LAST ITERATION: You MUST call submit_worker NOW with all the facts you found. Do not call other tools.{_findings_hint}",
                    }
                )

            import uuid as _uid

            _w_llm_id = f"worker_llm_call_{_uid.uuid4().hex[:6]}"
            if stream_callback:
                await stream_callback(
                    json.dumps(
                        {
                            "type": "thinking",
                            "step": {
                                "id": _w_llm_id,
                                "type": "llm_call",
                                "tool": "worker_llm_call",
                                "title": f"Sub-Agent Processing ({worker_model})",
                                "status": "in_progress",
                                "agent": "Sub-Agent",
                                "depth": 2,
                                "input": {
                                    "system_prompt": worker_sys[:2000],
                                    "recent_messages": w_messages[-2:],
                                },
                                "metadata": {
                                    "iteration": w_it,
                                    "model": worker_model,
                                    "messages_count": len(w_messages),
                                },
                                "items": [],
                            },
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

            _w_llm_t = time.time()
            try:
                res_w = await asyncio.wait_for(
                    worker_client.chat.completions.create(
                        messages=w_messages,
                        tools=_effective_schema,
                        **_build_completion_args(worker_model, role="worker"),
                    ),
                    timeout=300.0,
                )
            except Exception as w_err:
                agent_logger.error(
                    f"[Worker] API Request failed critically: {w_err}",
                    exc_info=True,
                )

                if stream_callback:
                    await stream_callback(
                        json.dumps(
                            {
                                "type": "thinking",
                                "step": {
                                    "id": _w_llm_id,
                                    "type": "llm_call",
                                    "tool": "worker_llm_call",
                                    "status": "completed",
                                    "agent": "Sub-Agent",
                                    "title": f"API failure: {str(w_err)[:40]}",
                                    "items": [],
                                },
                            },
                        )
                        + "\n"
                    )

                err_msg = str(w_err)
                if (
                    "<html" in err_msg.lower()
                    or "502" in err_msg
                    or "504" in err_msg
                    or "413" in err_msg
                    or "timeout" in err_msg.lower()
                ):
                    return f"WORKER_FALHOU: The Worker model API rejected the request (likely Payload/Context too large or Timeout). Try delegating fewer documents at a time or running precise text searches. Error: {err_msg[:200]}"
                return f"WORKER_FALHOU: Error calling the LLM API: {err_msg[:400]}"

            _w_llm_elapsed = time.time() - _w_llm_t

            _w_tok_p = (
                getattr(res_w.usage, "prompt_tokens", 0)
                if hasattr(res_w, "usage") and res_w.usage
                else 0
            )
            _w_tok_c = (
                getattr(res_w.usage, "completion_tokens", 0)
                if hasattr(res_w, "usage") and res_w.usage
                else 0
            )
            _w_tok_label = (
                f" • {(_w_tok_p or 0) + (_w_tok_c or 0)} tokens "
                f"(in:{_w_tok_p or 0} out:{_w_tok_c or 0})"
                if (_w_tok_p or _w_tok_c)
                else ""
            )

            if stream_callback:
                await stream_callback(
                    json.dumps(
                        {
                            "type": "thinking",
                            "step": {
                                "id": _w_llm_id,
                                "type": "llm_call",
                                "tool": "worker_llm_call",
                                "title": f"Sub-Agent responded in {_w_llm_elapsed:.1f}s{_w_tok_label}",
                                "status": "completed",
                                "agent": "Sub-Agent",
                                "depth": 2,
                                "metadata": {
                                    "iteration": w_it,
                                    "model": worker_model,
                                    "messages_count": len(w_messages),
                                    "duration_s": _w_llm_elapsed,
                                    "tokens_prompt": _w_tok_p,
                                    "tokens_completion": _w_tok_c,
                                },
                                "output": getattr(res_w.choices[0].message, "content", "")
                                if res_w.choices
                                else "",
                            },
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )

            # Guard: some providers return choices=None on content filter or payload overflow
            if not res_w.choices:
                agent_logger.warning(
                    f"[Worker] iter {w_it + 1}: LLM returned empty/None choices — trying to submit partial result"
                )
                # If we already have tool results from previous iterations, use them as summary
                tool_outputs = [
                    m.get("content", "")
                    for m in w_messages
                    if isinstance(m, dict) and m.get("role") == "tool" and m.get("content")
                ]
                if tool_outputs:
                    w_res_summary = "\n\n".join(str(t)[:2000] for t in tool_outputs[:5])
                    agent_logger.info(
                        f"[Worker] Recovered {len(tool_outputs)} tool results as fallback ({len(w_res_summary)} chars)"
                    )
                else:
                    w_res_summary = (
                        f"FAILURE: Worker LLM returned an empty response at iteration {w_it + 1}"
                    )
                break

            msg_w = res_w.choices[0].message
            tc_count = len(msg_w.tool_calls or [])
            tool_names = ", ".join([tc.function.name for tc in msg_w.tool_calls or []])
            agent_logger.info(
                f"[⏱ Worker LLM] iter {w_it + 1} in {_w_llm_elapsed:.2f}s → "
                f"{tc_count} tool_calls ({tool_names or 'none'})"
                f"{', content=' + str(msg_w.content)[:80] if msg_w.content else ''}"
            )
            _prof_end(
                _sp_wllm,
                f"tool_calls={tc_count} ({tool_names}), content={str(msg_w.content)[:100] if msg_w.content else 'none'}",
            )
            _sp_wllm["full_response"] = (
                str(msg_w.content)[:500] if msg_w.content else f"[{tc_count} tool calls]"
            )
            w_messages.append(msg_w)

            if not msg_w.tool_calls:
                # Worker generated content but forgot to call submit_worker.
                # Capture the content directly as the final result if it is rich.
                raw_content = str(msg_w.content or "").strip()
                if raw_content and len(raw_content) > 50:
                    agent_logger.info(
                        f"[Worker] iter {w_it + 1}: No tool_calls but rich content ({len(raw_content)}c) — using it as the result"
                    )
                    w_res_summary = raw_content
                    break
                else:
                    # Empty/None content — Remove msg_w from history to avoid
                    # invalid payload (Gemini rejects assistant messages without content)
                    w_messages.pop()
                    agent_logger.warning(
                        f"[Worker] iter {w_it + 1}: No tool_calls and no useful content — forcing submit"
                    )
                    w_messages.append(
                        {
                            "role": "user",
                            "content": "You stopped calling tools. Analyze the available content and send the result via 'submit_worker'.",
                        }
                    )
                    continue

            # [Slice 34] Doom Loop Detection extracted for orchestrator/worker_resilience.py
            from pathyderm.agents.worker_resilience import detect_and_block_doom_loop

            if detect_and_block_doom_loop(
                msg_w, w_messages, worker_schema, _tool_call_fingerprints
            ):
                continue

            # [Slice 33] _exec_subtool extracted for orchestrator/worker_subtool.py
            from pathyderm.agents.worker_subtool import execute_subtool

            async def _exec_subtool(tc):
                return await execute_subtool(
                    tc=tc,
                    rag_instance=rag_instance,
                    global_config=global_config,
                    namespace=namespace,
                    query=query,
                    memory=memory,
                    stream_callback=stream_callback,
                    prof_start=_prof_start,
                    prof_end=_prof_end,
                    worker_model=worker_model,
                    friendly=_friendly,
                )

            _sp_wgather = _prof_start(
                f"Sub-Agent Execution (parallel, {tc_count} tools)",
                f"Sub-Agent ({worker_model})",
                "worker_tool_gather",
                " | ".join(
                    [f"{tc.function.name}({tc.function.arguments[:60]})" for tc in msg_w.tool_calls]
                ),
            )
            _w_gather_t = time.time()
            gathered = await asyncio.gather(*[_exec_subtool(tc) for tc in msg_w.tool_calls])
            _w_gather_elapsed = time.time() - _w_gather_t

            w_results_preview = " | ".join([f"{fn}: {len(str(out))}c" for _, fn, out in gathered])
            agent_logger.info(
                f"[⏱ Worker Gather] {len(gathered)} tools in {_w_gather_elapsed:.3f}s → {w_results_preview[:200]}"
            )
            _prof_end(_sp_wgather, f"{len(gathered)} results: {w_results_preview}")

            has_submitted = False

            for tc, fn, out in gathered:
                if fn == "submit_worker":
                    w_res_summary = out
                    has_submitted = True
                else:
                    w_messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": tc.id,
                            "name": fn,
                            "content": out,
                        }
                    )

            if has_submitted:
                agent_logger.info(
                    f"[⏱ Worker iter {w_it + 1}] completed in {time.time() - _w_iter_t:.2f}s (submitted)"
                )
                break

            # [Slice 34] Recovery Nudge + Schema Pruning extracted for orchestrator/worker_resilience.py
            from pathyderm.agents.worker_resilience import apply_recovery_nudge

            apply_recovery_nudge(
                gathered=gathered,
                worker_schema=worker_schema,
                w_messages=w_messages,
                tool_empty_counts=_tool_empty_counts,
                pruned_tools=_pruned_tools,
                tool_findings=_tool_findings,
            )

            agent_logger.info(
                f"[⏱ Worker iter {w_it + 1}] completed in {time.time() - _w_iter_t:.2f}s (continuing)"
            )

        except Exception as w_e:
            w_res_summary = f"Worker FAILURE at iteration {w_it}: {w_e!s}"
            agent_logger.error(f"[Worker] FAILURE iter {w_it + 1}: {w_e}")
            break

    # POST-LOOP RECOVERY: If worker never called submit_worker, recovery from tool results
    # This prevents the "FAILURE: No conclusion submitted." (33 chars) → WORKER_FALHOU shell
    _lower_sum = w_res_summary.lower()
    _is_failure_phrase = any(
        phrase in _lower_sum
        for phrase in [
            "não foi possível encontrar",
            "não consegui encontrar",
            "não existem informações",
            "nenhum documento",
            "nenhuma evidência",
        ]
    )
    if _is_failure_phrase or "FAILURE:" in w_res_summary or len(w_res_summary) < 100:
        _recovered_parts = []
        for m in w_messages:
            if isinstance(m, dict):
                if m.get("role") == "tool" and m.get("content"):
                    content = str(m["content"])
                    if len(content) > 30 and "Erro" not in content[:50]:
                        _recovered_parts.append(content[:2000])
                elif m.get("role") == "assistant" and hasattr(m, "content") and m.content:
                    _recovered_parts.append(str(m.content)[:2000])
            elif hasattr(m, "content") and m.content and len(str(m.content)) > 50:
                _recovered_parts.append(str(m.content)[:2000])

        if _recovered_parts:
            w_res_summary = "\n\n".join(_recovered_parts[:5])
            agent_logger.info(
                f"[Worker Recovery] Worker did not call submit_worker, but recovered "
                f"{len(_recovered_parts)} blocks of tool results ({len(w_res_summary)} chars total)"
            )
        else:
            agent_logger.warning(
                "[Worker Recovery] No useful content found in the worker messages"
            )

    agent_logger.info(
        f"[⏱ Worker TOTAL] {time.time() - _worker_t0:.2f}s, "
        f"{w_it + 1} iterations, result={len(w_res_summary)} chars"
    )
    if stream_callback:
        await stream_callback(
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": _w_spawn_id,
                        "type": "reasoning",
                        "status": "completed",
                        "output": w_res_summary[:4000],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    return w_res_summary

import asyncio as _aio
import json
import re
from collections.abc import AsyncGenerator
from typing import Any

from pathyderm.agents.agent_tools import AGENT_TOOLS_SCHEMA

# Compat imports for synthetic tools
from pathyderm.agents.utils import (
    _INVERSE_TOOL_MAP,
    _extract_answer_from_leaked_text,
    _extract_retry_delay_seconds,
    _is_garbage_text,
    _microcompact,
    _protect_tool_invariants,
    _prune_old_tool_outputs,
)
from pathyderm.lib.utils import logger as agent_logger


def _friendly(name: str) -> str:
    """Format name for UI."""
    return name.replace("_", " ").title()


def _prof_end(
    span: dict,
    output_summary: str = "",
    profiler_timeline: list | None = None,
    profiler_totals: dict | None = None,
):
    import time

    span["duration_s"] = round(time.time() - span.get("_abs_start", time.time()), 3)
    span["output_summary"] = output_summary[:300] if output_summary else ""
    span.pop("_abs_start", None)
    if profiler_timeline is not None:
        profiler_timeline.append(span)
    if profiler_totals is not None:
        cat = span.get("tool") or span.get("label", "other")
        profiler_totals[cat] = profiler_totals.get(cat, 0) + span["duration_s"]


async def execute_llm_inference(
    client,
    messages: list[dict[str, Any]],
    active_tools: list[dict[str, Any]],
    tool_choice: str,
    completion_args: dict[str, Any],
    iteration: int,
    model_name: str,
    provider: str,
    memory: Any,
    rag_instance: Any,
    global_config: dict[str, Any],
    namespace: str,
    query: str,
    api_key_val: Any,
    llm_start_time: float,
    prof_llm_state: dict,
    profiler_timeline: list,
    profiler_totals: dict,
    max_output_recovery_count: int,
    max_iterations: int,
    effective_max_iterations: int,
    build_completion_args_fn: Any,
    worker_model: Any,
) -> AsyncGenerator[str | dict[str, Any], None]:
    """
    Run the HTTP call to LLM (LiteLLM/OpenAI) with Exponential Retry,
    Overflow Recovery and Initial Parsing of answers/leaks.
    Yields strings JSON for the frontend and in the end yield a Dict with the mutated state.
    """
    import time as _ae_time

    _is_gemini_oauth_runtime = (
        provider in ("gemini", "google_oauth")
        and isinstance(api_key_val, str)
        and api_key_val.startswith("oauth:")
    )
    _max_retries = 1 if _is_gemini_oauth_runtime else 3
    _retry_delay = 1.0

    response = None
    _transition_reason = None
    _MAX_OUTPUT_RECOVERY_LIMIT = 3

    for _attempt in range(_max_retries):
        try:
            response = await client.chat.completions.create(
                messages=messages,
                tools=active_tools,
                tool_choice=tool_choice,
                **completion_args,
            )
            break  # Success, exit the retry loop

        except Exception as _llm_err:
            _err_str = str(_llm_err).lower()
            _err_code = getattr(_llm_err, "status_code", 0) or 0

            # Category 1: Rate Limit (429) or Server Error
            if _err_code in (429, 500, 502, 503, 504, 524) or any(
                k in _err_str
                for k in [
                    "rate_limit",
                    "too many requests",
                    "overloaded",
                    "<html",
                    "gateway",
                    "timeout",
                ]
            ):
                _wait = _retry_delay * (2**_attempt)
                _retry_hint = (
                    _extract_retry_delay_seconds(str(_llm_err))
                    if _is_gemini_oauth_runtime
                    else None
                )
                if _retry_hint is not None:
                    _wait = max(_wait, _retry_hint + 0.35)
                _wait = min(_wait, 30.0)
                agent_logger.warning(
                    f"[ErrorRecovery] Rate limit/server error (HTTP {_err_code}). "
                    f"Attempt {_attempt + 1}/{_max_retries}. Waiting {_wait:.1f}s..."
                )
                if _attempt < _max_retries - 1:
                    await _aio.sleep(_wait)
                    continue
                raise

            # Category 2: Context Overflow
            elif (
                "context_length" in _err_str
                or "maximum context" in _err_str
                or "payload too large" in _err_str
                or ("token" in _err_str and ("exceed" in _err_str or "limit" in _err_str))
            ):
                agent_logger.warning(
                    "[ErrorRecovery] Context overflow detected. Applying aggressive compaction..."
                )
                if _attempt < _max_retries - 1:
                    messages = _microcompact(messages)
                    messages = _prune_old_tool_outputs(
                        messages, max_tool_tokens=10000, preserve_tail=4
                    )
                    messages = _protect_tool_invariants(messages, max_chars=50000)
                    continue
                raise

            # Category 3: Temperature rejection
            elif "temperature" in _err_str or "unsupported_value" in _err_str:
                agent_logger.warning(
                    f"[ErrorRecovery] Model rejected temperature param, retrying without: {_llm_err}"
                )
                completion_args.pop("temperature", None)
                completion_args.pop("top_p", None)
                continue

            # Category 4: tool_choice mode not supported
            elif (
                "tool_choice" in _err_str
                or "forced function" in _err_str
                or "mode = any" in _err_str
            ):
                agent_logger.warning(
                    f"[ErrorRecovery] tool_choice='{tool_choice}' not supported. Degrading to 'auto'."
                )
                tool_choice = "auto"
                continue

            # Specific Category: 401 Unauthorized
            elif (
                _err_code == 401
                or "unauthenticated" in _err_str
                or "missing required authentication" in _err_str
            ):
                _msg = "WORKER_FALHOU: Authentication error (401). Check the credentials."
                agent_logger.error(_msg)
                raise ValueError(_msg) from _llm_err

            else:
                raise

    if response is None:
        agent_logger.error(
            f"[ErrorRecovery] All {_max_retries} attempts failed. Skipping iteration."
        )
        _prof_end(
            prof_llm_state, "ERROR: all retries exhausted", profiler_timeline, profiler_totals
        )
        yield {
            "action": "continue",
            "transition_reason": "error_recovery_exhausted",
            "messages": messages,
        }
        return

    if not response.choices:
        agent_logger.error(
            f"[Orchestrator] Iteration {iteration}: LLM returned empty/None choices — skipping"
        )
        _prof_end(prof_llm_state, "ERROR: choices=None", profiler_timeline, profiler_totals)
        messages.append(
            {
                "role": "user",
                "content": "ERROR: Your last response was empty. Try again with a shorter response or use submit_answer.",
            }
        )
        yield {"action": "continue", "transition_reason": "choices_empty", "messages": messages}
        return

    msg = response.choices[0].message

    # [Anti-Loop Secondary] Intercepts models that go into degenerative loop
    # within the asynchronous engine (which does not stream by chunk and receives the bulk).
    if getattr(msg, "content", None) and len(msg.content) > 1000:
        _content = msg.content
        for size in [150, 250]:
            tail = _content[-size:]
            if _content.count(tail) >= 4:
                first_idx = _content.find(tail)
                second_idx = _content.find(tail, first_idx + len(tail))
                if second_idx != -1:
                    msg.content = (
                        _content[: second_idx + len(tail)]
                        + "\n\n[WARNING: The model entered a repetitive reasoning loop and was interrupted for structural safety.]"
                    )
                break

    tc_list = getattr(msg, "tool_calls", None) or []
    _finish_reason = getattr(response.choices[0], "finish_reason", None)

    # --- MAX OUTPUT TOKENS RECOVERY ---
    if _finish_reason == "length" and max_output_recovery_count < _MAX_OUTPUT_RECOVERY_LIMIT:
        # Before entering expensive recovery, check if the truncated text
        # already contains a valid tool call. If so, skip recovery and let
        # the text-tool interception logic below handle it immediately.
        _truncated_text = str(getattr(msg, "content", "") or "")
        _has_embedded_tool = False
        if _truncated_text:
            for _em in re.finditer(r"\[([a-zA-Z_]\w*)\s*\((.*?)\)\]", _truncated_text, re.DOTALL):
                _em_name = _em.group(1).lower().strip()
                _em_cand = _INVERSE_TOOL_MAP.get(_em_name, _em_name)
                if _em_cand in AGENT_TOOLS_SCHEMA or _em_cand == "submit_answer":
                    _has_embedded_tool = True
                    agent_logger.info(
                        f"[MaxOutputRecovery] Truncated response contains tool call '{_em_cand}' — "
                        f"skipping recovery, will execute via text interception"
                    )
                    break

        if not _has_embedded_tool:
            max_output_recovery_count += 1
            agent_logger.warning(
                f"[MaxOutputRecovery] Truncated response. Attempt {max_output_recovery_count}/{_MAX_OUTPUT_RECOVERY_LIMIT}."
            )
            _msg_dict = msg.model_dump(exclude_unset=True)
            if _msg_dict.get("name") is None:
                _msg_dict.pop("name", None)
            if _msg_dict.get("content") == "":
                _msg_dict["content"] = None
            # Strip OpenAI-only fields that Groq/DeepInfra/others reject as
            # "property 'X' is unsupported." None of them are used on the pipeline.
            for _k in ("refusal", "audio", "annotations"):
                _msg_dict.pop(_k, None)
            messages.append(_msg_dict)
            messages.append(
                {
                    "role": "user",
                    "content": "Alert: Your previous response exceeded the maximum allowed text and was cut off in the middle. Continue writing from the last word you generated.",
                }
            )

            yield (
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"output_recovery_{iteration}",
                            "type": "reasoning",
                            "title": f"⚠️ Truncated response — continuing ({max_output_recovery_count}/{_MAX_OUTPUT_RECOVERY_LIMIT})",
                            "status": "in_progress",
                            "items": [
                                f"finish_reason: {_finish_reason}",
                                f"Partial content: {str(msg.content)[:200] if msg.content else 'none'}",
                            ],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

            yield (
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"llm_call_{iteration}",
                            "type": "llm_call",
                            "status": "completed",
                            "title": "LLM truncated — triggering recovery",
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

            yield {
                "action": "continue",
                "transition_reason": f"max_output_recovery_{max_output_recovery_count}",
                "messages": messages,
                "max_output_recovery_count": max_output_recovery_count,
            }
            return

    elif _finish_reason == "length" and max_output_recovery_count >= _MAX_OUTPUT_RECOVERY_LIMIT:
        max_output_recovery_count = 0
    else:
        max_output_recovery_count = 0

    _prof_end(
        prof_llm_state,
        f"tool_calls={len(tc_list)}, content={str(msg.content)[:100] if msg.content else 'none'}",
        profiler_timeline,
        profiler_totals,
    )
    prof_llm_state["full_response"] = (
        str(msg.content)[:500] if msg.content else f"[{len(tc_list)} tool calls]"
    )

    _llm_elapsed = _ae_time.time() - llm_start_time
    _tools_summary = (
        f"{len(tc_list)} tools" if tc_list else "direct answer" if msg.content else "empty"
    )

    _llm_tokens_prompt = (
        getattr(response.usage, "prompt_tokens", None)
        if hasattr(response, "usage") and response.usage
        else None
    )
    _llm_tokens_compl = (
        getattr(response.usage, "completion_tokens", None)
        if hasattr(response, "usage") and response.usage
        else None
    )
    _tok_label = ""
    if _llm_tokens_prompt is not None or _llm_tokens_compl is not None:
        _p = _llm_tokens_prompt or 0
        _c = _llm_tokens_compl or 0
        _tok_label = f" • {_p + _c} tokens (in:{_p} out:{_c})"
    _llm_tokens_reason = 0
    if hasattr(response, "usage") and response.usage:
        _compl_details = getattr(response.usage, "completion_tokens_details", None)
        if _compl_details is not None:
            _llm_tokens_reason = getattr(_compl_details, "reasoning_tokens", 0) or 0

    # Persist TokenLog for agent path (OpenAI SDK is called directly here,
    # without going through openai.py/openrouter.py — so token logging needs to be
    # done here, reading thread_uuid/folder_id injected by agent_query_stream).
    if (_llm_tokens_prompt or _llm_tokens_compl) and (
        global_config.get("_thread_uuid_for_audit") or global_config.get("_folder_id_for_audit")
    ):
        try:
            from pathyderm.llm.audit_logger import log_token_usage_async

            _aio.create_task(  # noqa: RUF006 - fire-and-forget background task
                log_token_usage_async(
                    model=model_name,
                    prompt_tokens=_llm_tokens_prompt or 0,
                    completion_tokens=_llm_tokens_compl or 0,
                    reasoning_tokens=_llm_tokens_reason,
                    total_tokens=(_llm_tokens_prompt or 0) + (_llm_tokens_compl or 0),
                    thread_uuid=global_config.get("_thread_uuid_for_audit"),
                    folder_id=global_config.get("_folder_id_for_audit"),
                )
            )
        except Exception as _e:
            agent_logger.warning(f"[TokenLog] Failed to schedule persistence: {_e}")

    yield (
        json.dumps(
            {
                "type": "thinking",
                "step": {
                    "id": f"llm_call_{iteration}",
                    "type": "llm_call",
                    "tool": "llm_call",
                    "title": f"LLM responded in {_llm_elapsed:.1f}s → {_tools_summary}{_tok_label}",
                    "status": "completed",
                    "metadata": {
                        "model": model_name,
                        "iteration": iteration,
                        "duration_s": round(_llm_elapsed, 2),
                        "tool_calls_count": len(tc_list),
                        "tool_calls": [tc.function.name for tc in tc_list] if tc_list else [],
                        "has_content": bool(msg.content),
                        "tokens_prompt": _llm_tokens_prompt,
                        "tokens_completion": _llm_tokens_compl,
                    },
                    "output": str(msg.content)[:4000]
                    if msg.content
                    else f"[{len(tc_list)} tool calls]",
                    "items": [],
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )

    if getattr(msg, "content", None):
        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": f"agent_thought_{iteration}",
                        "type": "reasoning",
                        "title": "AI Reasoning",
                        "status": "completed",
                        "items": [msg.content],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )
    elif getattr(msg, "reasoning_content", None):
        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": f"agent_thought_{iteration}",
                        "type": "reasoning",
                        "title": "AI Reasoning",
                        "status": "completed",
                        "items": [msg.reasoning_content],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

    _msg_dict = msg.model_dump(exclude_unset=True)
    if _msg_dict.get("name") is None:
        _msg_dict.pop("name", None)
    if _msg_dict.get("content") == "":
        _msg_dict["content"] = None
    # Strip OpenAI-only fields that Groq/DeepInfra/others reject as
    # "property 'X' is unsupported." None of them are used on the pipeline.
    for _k in ("refusal", "audio", "annotations"):
        _msg_dict.pop(_k, None)
    messages.append(_msg_dict)

    if not tc_list:
        if msg.content:
            raw_text = msg.content.strip()
            leaked = _extract_answer_from_leaked_text(raw_text)
            if leaked:
                _search_tools_used = set(memory.scratchpad.get("_search_tools_used", []))
                has_investigated = bool(
                    _search_tools_used
                    & {
                        "rag_search",
                        "pathrag_search",
                        "spawn_worker",
                        "keyword_search",
                        "grep_search_db",
                        "sql_query",
                        "read_document",
                        "read_chunk_detail",
                    }
                )
                if iteration <= 2 and not has_investigated:
                    messages.append(
                        {
                            "role": "user",
                            "content": "ATTENTION: You tried to answer without having investigated the documents with tools. Use pathrag_search or spawn_worker before answering.",
                        }
                    )
                    yield {
                        "action": "continue",
                        "transition_reason": "leaked_answer_blocked",
                        "messages": messages,
                        "max_output_recovery_count": max_output_recovery_count,
                    }
                    return

                _has_been_challenged = memory.scratchpad.get("_devil_advocate_triggered", False)
                if not _has_been_challenged and iteration <= 4:
                    memory.scratchpad["_devil_advocate_triggered"] = True
                    messages.append(
                        {
                            "role": "user",
                            "content": "ATTENTION (SCIENTIFIC METHOD): Decide whether your FASE_DE_REFUTAÇÃO was really carried out honestly. Search for counterexamples.",
                        }
                    )
                    yield (
                        json.dumps(
                            {
                                "type": "thinking",
                                "step": {
                                    "id": f"dev_adv_leaked_{iteration}",
                                    "type": "reasoning",
                                    "title": "🛡️ Triggering Adversarial Analysis Protocol on the Local LLM",
                                    "status": "in_progress",
                                    "items": [
                                        "Forcing the LLM to question its own counter-argumentation."
                                    ],
                                },
                            },
                            ensure_ascii=False,
                        )
                        + "\n"
                    )
                    yield {
                        "action": "continue",
                        "transition_reason": "devils_advocate_intervention",
                        "messages": messages,
                        "max_output_recovery_count": max_output_recovery_count,
                    }
                    return

                final_citations = leaked["citations"]
                inline_ids = set(re.findall(r"\[E([^|\]]+)", raw_text))
                for iid in inline_ids:
                    iid_clean = iid.strip()
                    ctx_item = memory.scratchpad.get("retrieved_context_data", {}).get(iid_clean)
                    if ctx_item:
                        final_citations.append(
                            {
                                "source": ctx_item.get("filename", "Unknown"),
                                "document_id": iid_clean,
                            }
                        )
                yield {
                    "action": "break",
                    "final_answer": leaked["answer"],
                    "final_citations": final_citations,
                    "final_confidence": leaked["confidence"],
                    "messages": messages,
                    "max_output_recovery_count": max_output_recovery_count,
                }
                return

            # F1: Intercepts tool calls written as text
            # Strict Regex: requires [tool_name(args)] — name should be valid identifier
            text_tool_match = None
            synth_tool_name = None
            for m in re.finditer(r"\[([a-zA-Z_]\w*)\s*\((.*?)\)\]", raw_text, re.DOTALL):
                synth_tool_name_raw = m.group(1).lower().strip()
                cand = _INVERSE_TOOL_MAP.get(synth_tool_name_raw, synth_tool_name_raw)
                if cand in AGENT_TOOLS_SCHEMA or cand == "submit_answer":
                    text_tool_match = m
                    synth_tool_name = cand
                    raw_text = raw_text[: m.end()].strip()
                    if hasattr(msg, "content"):
                        msg.content = raw_text
                    break

            if text_tool_match:
                synth_args_raw = text_tool_match.group(2)
                synth_args = {}

                # regex that handles escaped quotes: (?:[^"\\]|\\.)*
                for kv in re.finditer(
                    r'(\w+)\s*=\s*(?:"((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\'|(\d+(?:\.\d+)?))',
                    synth_args_raw,
                ):
                    key = kv.group(1)
                    val = kv.group(2) or kv.group(3) or kv.group(4)
                    if key in ("_thought_process", "_rationale"):
                        continue
                    synth_args[key] = int(val) if val and val.isdigit() else (val or "")

                if synth_args:
                    synth_args_json = json.dumps(synth_args, sort_keys=True)
                    _last_t = memory.scratchpad.get("_last_synth_tool")
                    _last_a = memory.scratchpad.get("_last_synth_args")
                    if synth_tool_name == _last_t and synth_args_json == _last_a:
                        plain_text = re.sub(
                            r"(?i)<think>.*?</think>|\[think\].*?\[/think\]|\[?[a-zA-Z_]+\(.*?\)\]?",
                            "",
                            raw_text,
                            flags=re.DOTALL,
                        ).strip()
                        synth_tool_name = "submit_answer"
                        synth_args = {
                            "answer": plain_text if len(plain_text) > 15 else "",
                            "citations": [],
                            "confidence": 0.5,
                        }
                    else:
                        memory.scratchpad["_last_synth_tool"] = synth_tool_name
                        memory.scratchpad["_last_synth_args"] = synth_args_json

                    if synth_tool_name == "submit_answer":

                        class DummyFunction:
                            def __init__(self, n, a):
                                self.name = n
                                self.arguments = a

                        class DummyTC:
                            def __init__(self, i, f):
                                self.id = i
                                self.function = f
                                self.type = "function"

                        import uuid as _s_uid

                        tc = DummyTC(
                            i=f"synth_{_s_uid.uuid4().hex[:8]}",
                            f=DummyFunction(synth_tool_name, json.dumps(synth_args)),
                        )
                        if getattr(msg, "tool_calls", None) is None:
                            msg.tool_calls = []
                        msg.tool_calls.append(tc)
                        tc_list = msg.tool_calls
                    else:
                        import uuid as _synth_uid

                        synth_tc_id = f"synth_{_synth_uid.uuid4().hex[:8]}"
                        yield (
                            json.dumps(
                                {
                                    "type": "thinking",
                                    "step": {
                                        "id": f"synth_{synth_tc_id}",
                                        "type": "tool_start",
                                        "title": f"{_friendly(synth_tool_name)} (synthetic)",
                                        "status": "running",
                                        "items": [f"Args: {synth_args}"],
                                    },
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )

                        try:
                            from pathyderm.agents.agent_tools import execute_tool as _exec_tool_fn

                            synth_result_raw = await _exec_tool_fn(
                                synth_tool_name,
                                synth_args,
                                rag_instance,
                                global_config,
                                namespace,
                                original_query=query,
                                memory=memory,
                                client=client,
                                build_completion_args=build_completion_args_fn,
                                worker_model=worker_model,
                            )
                            compacted = memory.micro_compact(synth_tool_name, synth_result_raw)
                            messages.append(
                                {
                                    "role": "user",
                                    "content": f"[System Observation: Tool '{synth_tool_name}' executed]\n{compacted}\nBaseado nisso, continue.",
                                }
                            )
                            yield (
                                json.dumps(
                                    {
                                        "type": "thinking",
                                        "step": {
                                            "id": f"synth_{synth_tc_id}",
                                            "type": "tool_finish",
                                            "title": f"{_friendly(synth_tool_name)} completed",
                                            "status": "completed",
                                            "output": compacted[:500],
                                            "items": [],
                                        },
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                            memory.scratchpad["_text_only_count"] = 0
                            yield {
                                "action": "continue",
                                "transition_reason": "synthetic_tool_executed",
                                "messages": messages,
                                "max_output_recovery_count": max_output_recovery_count,
                            }
                            return
                        except Exception as e:
                            agent_logger.error(f"Synthetic tool call failed: {e}")

            # DeepRead pattern
            _search_tools_used = set(memory.scratchpad.get("_search_tools_used", []))
            has_investigated = bool(
                _search_tools_used
                & {
                    "rag_search",
                    "pathrag_search",
                    "spawn_worker",
                    "keyword_search",
                    "grep_search_db",
                    "sql_query",
                    "read_document",
                    "read_chunk_detail",
                }
            )
            _has_inline_citations = bool(re.search(r"\[(?:E\d|id_doc:)", raw_text))

            # Strip internal reasoning (Devil's Advocate) before accepting as an answer
            from pathyderm.agents.utils import _strip_reasoning_preamble

            _clean_answer = _strip_reasoning_preamble(raw_text)

            if (
                has_investigated
                and not _is_garbage_text(raw_text)
                and _has_inline_citations
                and not tc_list
            ):
                # If the strip removed the reasoning and left a real answer, use it
                _emit_text = _clean_answer if _clean_answer else raw_text
                if _is_garbage_text(_emit_text):
                    # Everything was reasoning — do not break, fall into recovery
                    pass
                else:
                    final_citations = []
                    inline_ids = set(re.findall(r"\[E([^|\]]+)", _emit_text))
                    for iid in inline_ids:
                        iid_clean = iid.strip()
                        ctx_item = memory.scratchpad.get("retrieved_context_data", {}).get(
                            iid_clean
                        )
                        if ctx_item:
                            final_citations.append(
                                {
                                    "source": ctx_item.get("filename", "Unknown"),
                                    "document_id": iid_clean,
                                }
                            )
                    yield {
                        "action": "break",
                        "final_answer": _emit_text,
                        "final_citations": final_citations,
                        "final_confidence": 0.7,
                        "messages": messages,
                        "max_output_recovery_count": max_output_recovery_count,
                    }
                    return
            elif (
                has_investigated
                and not _is_garbage_text(raw_text)
                and not _has_inline_citations
                and not tc_list
            ):
                pass  # let it fall through
            elif iteration >= effective_max_iterations - 1 and not tc_list:
                _emit_text = _clean_answer if _clean_answer else raw_text
                if not _is_garbage_text(_emit_text):
                    yield {
                        "action": "break",
                        "final_answer": _emit_text,
                        "final_citations": [],
                        "final_confidence": 0.5,
                        "messages": messages,
                        "max_output_recovery_count": max_output_recovery_count,
                    }
                    return
                # If it is garbage, do not break — fall into continue/recovery below
            elif not tc_list:
                messages.append(
                    {
                        "role": "user",
                        "content": "You answered with direct text, but you have not investigated yet. Use pathrag_search or spawn_worker before answering.",
                    }
                )
                yield {
                    "action": "continue",
                    "transition_reason": "text_only_nudge",
                    "messages": messages,
                    "max_output_recovery_count": max_output_recovery_count,
                }
                return

        elif not tc_list:
            _has_search_results = bool(memory.scratchpad.get("retrieved_context_data"))
            if _has_search_results:
                messages.append(
                    {
                        "role": "user",
                        "content": "Your response was empty. Call 'submit_answer' NOW.",
                    }
                )
            else:
                messages.append(
                    {
                        "role": "user",
                        "content": "Your last response was empty. Use 'submit_answer' or run a search.",
                    }
                )
            yield {
                "action": "continue",
                "transition_reason": "empty_response_nudge",
                "messages": messages,
                "max_output_recovery_count": max_output_recovery_count,
            }
            return

    # Normal success return — includes llm_content for semantic doom detection
    yield {
        "action": "process_tools",
        "tool_calls": tc_list,
        "messages": messages,
        "max_output_recovery_count": max_output_recovery_count,
        "llm_content": str(getattr(msg, "content", "") or ""),
    }

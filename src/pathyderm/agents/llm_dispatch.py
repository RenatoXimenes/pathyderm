"""
[Slice 26] LLM Inference Dispatcher — Extracted from agent_engine.py (Strangler Fig)

Consumes the async generator of `execute_llm_inference` (llm_caller.py) and translates
its internal protocol (NDJSON + control dicts) into a consolidated
state for the parent action loop.

The llm_caller emits:
    - `str` → NDJSON chunk (passes straight to parent's Yield)
    - `dict` with `action`:
        "continue"       → retry/overflow/etc → parent must `continue` in the while loop
        "break"          → final_answer ready via short-circuit → parent `break`
        "process_tools" → LLM returned tool_calls → parent follows for dispatch

Incremental updates of `messages` and `max_output_recovery_count` are
propagated via the same dict. `transition_reason` / `final_*` are only populated
when the corresponding action fires.

Async generator contract with out-dict:
    out["action"]: "continue" | "break" | "process_tools" | "none"
    out["messages"]: list (possibly replaced)
    out["max_output_recovery_count"]: int
    out["tool_calls"]: list (only if action=="process_tools")
    out["transition_reason"]: str
    out["final_answer"]: str (only if action=="break")
    out["final_citations"]: list (only if action=="break")
    out["final_confidence"]: float (only if action=="break")

Dead code removal legacy: the old monolith arrow `response = None` and
`_is_gemini_oauth_runtime` before dispatcher but never read — removed here.
"""

from collections.abc import AsyncGenerator
from typing import Any


async def run_llm_dispatch(
    client: Any,
    messages: list,
    active_tools: list,
    tool_choice: str,
    completion_args: dict,
    iteration: int,
    model_name: str,
    provider: str,
    memory: Any,
    rag_instance: Any,
    global_config: dict,
    namespace: str,
    query: str,
    api_key_val: str,
    llm_start_time: float,
    prof_llm_state: dict,
    profiler_timeline: list,
    profiler_totals: dict,
    max_output_recovery_count: int,
    max_iterations: int,
    effective_max_iterations: int,
    build_completion_args_fn,
    worker_model,
    transition_reason: str | None,
    out: dict,
) -> AsyncGenerator[str, None]:
    """Execute_llm_inference wheel and consolidates the resulting state in `out`."""
    from pathyderm.agents.llm_caller import execute_llm_inference

    action = "none"
    tool_calls: list = []
    final_answer = ""
    final_citations: list = []
    final_confidence = 0.5

    async for chunk in execute_llm_inference(
        client=client,
        messages=messages,
        active_tools=active_tools,
        tool_choice=tool_choice,
        completion_args=completion_args,
        iteration=iteration,
        model_name=model_name,
        provider=provider,
        memory=memory,
        rag_instance=rag_instance,
        global_config=global_config,
        namespace=namespace,
        query=query,
        api_key_val=api_key_val,
        llm_start_time=llm_start_time,
        prof_llm_state=prof_llm_state,
        profiler_timeline=profiler_timeline,
        profiler_totals=profiler_totals,
        max_output_recovery_count=max_output_recovery_count,
        max_iterations=max_iterations,
        effective_max_iterations=effective_max_iterations,
        build_completion_args_fn=build_completion_args_fn,
        worker_model=worker_model,
    ):
        if isinstance(chunk, str):
            yield chunk
        elif isinstance(chunk, dict):
            action_code = chunk.get("action")
            messages = chunk.get("messages", messages)
            max_output_recovery_count = chunk.get(
                "max_output_recovery_count", max_output_recovery_count
            )

            if action_code == "continue":
                transition_reason = chunk.get("transition_reason", transition_reason)
                action = "continue"
                break
            elif action_code == "break":
                final_answer = chunk.get("final_answer", "")
                final_citations = chunk.get("final_citations", [])
                final_confidence = chunk.get("final_confidence", 0.5)
                action = "break"
                break
            elif action_code == "process_tools":
                tool_calls = chunk.get("tool_calls", [])
                action = "process_tools"
                # [Slice 40] Semantic Doom Loop Detection — detecta pensamento
                # repetitive LLM (small models go into mental loop after
                # Devil's Advocate or when they find no answer).
                _llm_content = chunk.get("llm_content") or chunk.get("message_content")
                if _llm_content:
                    from pathyderm.agents.semantic_doom_detector import (
                        detect_semantic_doom,
                    )

                    if detect_semantic_doom(memory, _llm_content):
                        transition_reason = "semantic_doom_loop"
                        action = (
                            "continue"  # Close the loop — agent_engine detects and forces submit
                        )
                        # Flag mark for agent_engine trigger force_submit with empty answer
                        memory.scratchpad["_semantic_doom_break"] = True
                break

    out["action"] = action
    out["messages"] = messages
    out["max_output_recovery_count"] = max_output_recovery_count
    out["tool_calls"] = tool_calls
    out["transition_reason"] = transition_reason
    out["final_answer"] = final_answer
    out["final_citations"] = final_citations
    out["final_confidence"] = final_confidence

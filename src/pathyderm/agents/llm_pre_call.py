"""
[Slice 19] LLM Pre-Call Trace & Args — Extracted from agent_engine.py (Strangler Fig)

Executed immediately before `execute_llm_inference`. Responsible for:

1. Emit NDJSON thinking step `llm_call_{iteration}` with status=in_progress
   (UI uses this event to show indicator "model thinking...").
2. Start `LLM Call (Iteration N)` span profiler with user/system prompt cropped.
3. Build completion_args (default temperature 0.2) via build_completion_args_fn.

Async generator: yields the NDJSON trace, returns via `return` the tuple
(profiler_span, completion_args, llm_start_time). To consume:

    gen = emit_llm_pre_call(...)
    async for chunk in gen:
        yield chunk
    sp_llm, completion_args, llm_start_time = gen.value  # from StopAsyncIteration

Async generators do not support `return value`, so we use a mutable
container (dict) that the caller inspects after draining the yields.
"""

import json
import time
from collections.abc import AsyncGenerator


async def emit_llm_pre_call(
    iteration: int,
    max_iterations: int,
    model_name: str,
    system_prompt: str,
    messages: list,
    tool_choice: str,
    prof_start,
    build_completion_args_fn,
    out: dict,
) -> AsyncGenerator[str, None]:
    """Emitt trace NDJSON + starts profiler span + prepares completion_args.

    Result is returned in `out` (mutated in-place):
        out["sp_llm"] = profiler span dict
        out["completion_args"] = args dict for the provider
        out["llm_start_time"] = float (time.time())
    """
    llm_start_time = time.time()
    yield (
        json.dumps(
            {
                "type": "thinking",
                "step": {
                    "id": f"llm_call_{iteration}",
                    "type": "llm_call",
                    "tool": "llm_call",
                    "title": f"LLM Call → {model_name.split('/')[-1]}",
                    "status": "in_progress",
                    "input": {
                        "system_prompt": system_prompt[:2000] if system_prompt else "",
                        "recent_messages": [m for m in messages if isinstance(m, dict)][-3:],
                    },
                    "metadata": {
                        "model": model_name,
                        "iteration": iteration,
                        "messages_count": len(messages),
                        "tool_choice": str(tool_choice),
                        "agent": "Orchestrator",
                    },
                    "items": [
                        f"🧠 Model: {model_name}",
                        f"📨 {len(messages)} messages in context",
                        f"🔧 Tool choice: {tool_choice}",
                        f"🔄 Iteration: {iteration + 1}/{max_iterations}",
                    ],
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )

    sp_llm = prof_start(
        f"LLM Call (Iteration {iteration})",
        "Orchestrator",
        "llm_call",
        f"model={model_name}, msgs={len(messages)}",
    )
    sp_llm["system_prompt"] = (
        messages[0].get("content", "")[:500] if isinstance(messages[0], dict) else ""
    )
    sp_llm["user_prompt"] = (
        messages[-1].get("content", str(messages[-1]))[:500]
        if isinstance(messages[-1], dict)
        else str(messages[-1])[:500]
    )
    completion_args = build_completion_args_fn(model_name, {"temperature": 0.2})

    out["sp_llm"] = sp_llm
    out["completion_args"] = completion_args
    out["llm_start_time"] = llm_start_time

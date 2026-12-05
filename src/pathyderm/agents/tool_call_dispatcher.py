"""
[Slice 25] Tool Call Loop Dispatcher — Extracted from agent_engine.py (Strangler Fig)

Iterates over the `tool_calls` proposed by the LLM in the current iteration and, for each:

1. Safe parse of args (tool_calls with invalid JSON become `{}`).
2. TodoWrite reset: when `manage_todos` is called, resets `turns_since_todo_write`.
3. Query Dedup guard (delegated to `query_dedup.py`) — can block (continue),
   rewrite to submit_answer forced, or pass directly.
4. Emit NDJSON `tool_use in_progress` with descriptive items.
5. If `submit_answer`: records `submit_answer_received`, sets `submit_tc_info`
   and closes the loop with `break`. The other tools go to the `tasks` list for
   later parallel execution.

Async generator contract with out-dict:
    out["submit_tc_info"]: tuple[tc, t_args] | None
    out["tasks"]: list[tuple[tc, t_name, t_args]]

`tool_results_list` is mutated in-place by the dedup guard when a call is blocked.
"""

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


async def dispatch_tool_calls(
    tool_calls: list,
    memory: Any,
    iteration: int,
    tool_results_list: list,
    friendly,
    log_citation_event,
    summarize_registry,
    summarize_submit_payload,
    out: dict,
    retrieval_top_k: int = 15,
) -> AsyncGenerator[str, None]:
    """Walk through tool_calls and separate submit from the rest. Yields NDJSON tool_use steps."""
    from pathyderm.agents.query_dedup import apply_dedup_guard
    from pathyderm.generation.post_processor import build_trace_items

    submit_tc_info = None
    tasks: list = []

    for tc in tool_calls:
        t_name = tc.function.name
        try:
            t_args = json.loads(tc.function.arguments)
        except Exception:
            t_args = {}

        agent_logger.info(f"ITERATION {iteration} -> LLM invoked the tool: '{t_name}'")
        agent_logger.debug(f"Arguments received for '{t_name}': {t_args}")

        if t_name == "manage_todos":
            memory.turns_since_todo_write = 0

        dedup = apply_dedup_guard(
            t_name=t_name,
            t_args=t_args,
            tc_id=tc.id,
            memory=memory,
            tool_results_list=tool_results_list,
        )
        if dedup.action == "blocked_continue":
            continue
        t_name = dedup.t_name
        t_args = dedup.t_args

        # [Slice 36] Global pre-execution clamping (legacy_v1:4589-4597).
        # Defense against LLM hallucinating top_k=50 ignoring schema's description.
        from pathyderm.agents.tool_tier import clamp_tool_args_top_k

        t_args = clamp_tool_args_top_k(t_args, retrieval_top_k)

        # Track for tier scaling: if the LLM tried a higher-tier tool
        # (which did not arrive here because it was filtered by schema), the
        # agent_engine reads `_last_tool_attempt` on the next iter to climb.
        # Here we only record those who have arrived — but the actual scaling comes from
        # an upstream filtered attempt.

        trace_items = build_trace_items(t_name, t_args)
        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": f"tool_exec_{tc.id}",
                        "type": "tool_use",
                        "title": friendly(t_name),
                        "tool": t_name,
                        "input": t_args,
                        "status": "in_progress",
                        "agent": "Orchestrator",
                        "depth": 1,
                        "items": trace_items,
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

        if t_name == "submit_answer":
            log_citation_event(
                "submit_answer_received",
                iteration=iteration,
                payload=summarize_submit_payload(t_args),
                discovered_facts=memory.scratchpad.get("discovered_facts", []),
                tracked_valid_ids=memory.scratchpad.get("valid_document_ids", []),
                registry=summarize_registry(memory.source_registry, limit=25),
            )
            submit_tc_info = (tc, t_args)
            break
        else:
            tasks.append((tc, t_name, t_args))

    out["submit_tc_info"] = submit_tc_info
    out["tasks"] = tasks

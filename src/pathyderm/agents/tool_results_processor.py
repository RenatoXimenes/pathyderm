"""
[Slice 22] Tool Results Processor — Extracted from agent_engine.py (Strangler Fig)

Process `gathered_results` after the parallel asyncio.gather returns.
Responsible for:

1. Scratchpad bookkeeping:
   - `_has_used_tools = True` → lets you relax tool_choice in the next iteration
   - `_search_tools_used` → used to block leaked-answer downstream

2. Consecutive error tracking (RLM pattern):
   - Counts errors "Error executing", "WORKER_FALHOU", "Error:" in the first 50 chars
   - Signals `should_break=True` when 3 consecutive errors accumulate
   - Resets on any iteration without error

3. Append to tool_results_list + NDJSON tool_finish per result.
4. `todo_update` NDJSON when tool is `manage_todos`.
5. Code-Managed Step Advancement (OpenManus PlanningFlow pattern):
   - Step 0 → Step 1: search tools (pathrag_search, rag_search, keyword_search, list_documents)
   - Step 1 → Step 2: reading tools (spawn_worker, read_document, read_chunk_detail)
   - Step 2 → Step 3: record_findings
   - Step 3 → submit_answer is advanced by the submission logic itself (not here)

Contract: async generator that returns via out-dict:
    out["has_spawn_worker"]: bool — did a worker run? (to extend max_iterations)
    out["should_break"]: bool — 3 consecutive errors → quit the action loop
    out["current_step_index"]: int — new plan index (may have advanced)
"""

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


_STEP_ADVANCE_MAP = {
    0: {"pathrag_search", "rag_search", "keyword_search", "list_documents"},
    1: {"spawn_worker", "read_document", "read_chunk_detail"},
    2: {"record_findings"},
}


def _has_error_in_results(gathered_results: list) -> bool:
    for _, _, comp_res in gathered_results:
        if isinstance(comp_res, str) and (
            comp_res.startswith(("Error executing", "Erro ao executar"))
            or comp_res.startswith("WORKER_FALHOU")
            or "Error:" in comp_res[:50]
            or "Erro:" in comp_res[:50]
        ):
            return True
    return False


async def process_tool_results(
    gathered_results: list,
    memory: Any,
    tool_results_list: list,
    execution_plan: list | None,
    current_step_index: int,
    iteration: int,
    friendly: Any,  # callable: tool_name → friendly label
    out: dict,
) -> AsyncGenerator[str, None]:
    """Process results from the parallel gather; yields NDJSON and returns state to `out`."""
    has_spawn_worker = False
    should_break = False

    if gathered_results:
        memory.scratchpad["_has_used_tools"] = True
        prev_search = memory.scratchpad.get("_search_tools_used", [])
        for _, t_name_gathered, _ in gathered_results:
            if t_name_gathered not in prev_search:
                prev_search.append(t_name_gathered)
        memory.scratchpad["_search_tools_used"] = prev_search

        # Consecutive error tracking (RLM pattern)
        if _has_error_in_results(gathered_results):
            consec = memory.scratchpad.get("_consecutive_errors", 0) + 1
            memory.scratchpad["_consecutive_errors"] = consec
            agent_logger.warning(
                f"[ErrorThreshold] Consecutive error #{consec} (iteration {iteration})"
            )
            if consec >= 3:
                agent_logger.error(
                    f"[ErrorThreshold] {consec} consecutive errors — forcing loop exit (RLM pattern)."
                )
                should_break = True
        else:
            memory.scratchpad["_consecutive_errors"] = 0

    if should_break:
        out["has_spawn_worker"] = has_spawn_worker
        out["should_break"] = should_break
        out["current_step_index"] = current_step_index
        return

    for tc_res, t_name_res, compacted_result in gathered_results:
        if t_name_res == "spawn_worker":
            has_spawn_worker = True

        tool_results_list.append(
            {
                "role": "tool",
                "tool_call_id": tc_res.id,
                "name": t_name_res,
                "content": compacted_result,
            }
        )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": f"tool_exec_{tc_res.id}",
                        "type": "tool_finish",
                        "title": f"{friendly(t_name_res)} completed",
                        "tool": t_name_res,
                        "status": "completed",
                        "agent": "Orchestrator",
                        "depth": 1,
                        "output": compacted_result[:2000] if compacted_result else "",
                        "items": [],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

        if t_name_res == "manage_todos" and memory.todos:
            yield (
                json.dumps(
                    {"type": "todo_update", "todos": memory.todos},
                    ensure_ascii=False,
                )
                + "\n"
            )

        # Code-Managed Step Advancement
        if execution_plan and current_step_index < len(execution_plan):
            advance_tools = _STEP_ADVANCE_MAP.get(current_step_index, set())
            if t_name_res in advance_tools:
                current_step_index += 1
                agent_logger.info(
                    f"[PlanningFlow] Step {current_step_index - 1} → {current_step_index} "
                    f"(triggered by {t_name_res})"
                )

    out["has_spawn_worker"] = has_spawn_worker
    out["should_break"] = should_break
    out["current_step_index"] = current_step_index

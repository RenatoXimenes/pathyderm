"""
[Slice 20] Query Dedup Guard — Extracted from agent_engine.py (Strangler Fig)

Detect semantically duplicated searches and scale when loop persists:

- 1st duplicate: blocks the call, responds `[DUPLICATE]` in tool_results,
  and signals the caller to `continue`.
- ≥2nd duplicate: forces `submit_answer` (rewritten t_name/t_args),
  breaking the cycle.

The function is pure in terms of explicit side-effects:
- Increments/resets `memory.scratchpad["_dup_spins"]`.
- Register single search via `memory.record_search`.
- Append synthetic response in `tool_results_list` (in-place) when blocking.

Returns `DedupAction` with fields:
- `action`: "proceed" | "blocked_continue" | "forced_submit"
- `t_name`, `t_args`: possibly rewritten for submit_answer

The caller decides whether to use `continue` or proceed with rewritten t_name/t_args.
"""

import logging
from dataclasses import dataclass
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")

_SEARCH_TOOLS = (
    "spawn_worker",
    "rag_search",
    "pathrag_search",
    "keyword_search",
    "grep_search_db",
)


@dataclass
class DedupAction:
    action: str  # "proceed" | "blocked_continue" | "forced_submit"
    t_name: str
    t_args: dict


def _extract_search_query(t_name: str, t_args: dict) -> str:
    if t_name == "keyword_search":
        return str(t_args.get("term", ""))
    if t_name == "grep_search_db":
        return str(t_args.get("regex_pattern", ""))
    if t_name == "spawn_worker":
        return str(t_args.get("prompt", t_args.get("task", "")))
    return str(t_args.get("query", ""))


def apply_dedup_guard(
    t_name: str,
    t_args: dict,
    tc_id: str,
    memory: Any,
    tool_results_list: list,
) -> DedupAction:
    """Apply dedup guard. Only acts in search tools; others pass directly."""
    if t_name not in _SEARCH_TOOLS:
        return DedupAction("proceed", t_name, t_args)

    search_query = _extract_search_query(t_name, t_args)

    if memory.is_duplicate_search(t_name, search_query):
        spin_key = "_dup_spins"
        spins = memory.scratchpad.get(spin_key, 0) + 1
        memory.scratchpad[spin_key] = spins

        if spins >= 2:
            agent_logger.warning(
                "Pipeline identified a persistent DUPLICATE NATIVE LOOP. Forcing submit_answer."
            )
            return DedupAction(
                action="forced_submit",
                t_name="submit_answer",
                t_args={"answer": "", "citations": [], "confidence": 0.5},
            )

        agent_logger.warning(f"QueryDedup: Blocking duplicate search: '{search_query}'")
        tool_results_list.append(
            {
                "role": "tool",
                "tool_call_id": tc_id,
                "name": t_name,
                "content": "[DUPLICATE] This search has already been run. Use synonyms or another tool.",
            }
        )
        return DedupAction("blocked_continue", t_name, t_args)

    memory.scratchpad["_dup_spins"] = 0
    if search_query:
        memory.record_search(t_name, search_query)
    return DedupAction("proceed", t_name, t_args)

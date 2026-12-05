"""
[Slice 38] Exploration Drift Detector — restored from legacy_v1:3501-3544.

Structural Circuit-breaker: when the agent runs for N/2 iterations with 0
facts discovered, injects a factual nudge into the history describing the
loop status (tools tried, tools still available); the model decides
on its own how to respond to the state.

## When it fires

- `iteration == max_iterations // 2` (only once per session, idempotent)
- ≥1 tool used (if there is no basis to diagnose drift)
- 0 facts discovered in scratchpad
- Flag `_drift_nudged` not yet activated

## Effect

Injects a `role=user` message into `messages` with the loop status.
Mutates `memory.scratchpad["_drift_nudged"] = True` so it does not re-fire.
"""

import logging

agent_logger = logging.getLogger("PathRAG_Agent")


_ALL_SEARCH_TOOLS = frozenset({"pathrag_search", "keyword_search", "grep_search_db"})


def maybe_inject_drift_nudge(
    iteration: int,
    max_iterations: int,
    memory,
    messages: list,
    query: str,
) -> bool:
    """If you detect drift, inject nudge into `messages` and flag tag. True returns injected."""
    drift_threshold = max(3, max_iterations // 2)
    if iteration != drift_threshold:
        return False

    if memory.scratchpad.get("_drift_nudged", False):
        return False

    tools_used = set(memory.scratchpad.get("_search_tools_used", []))
    if not tools_used:
        return False  # Agent hasn't used any tool yet, early

    facts_found = len(memory.scratchpad.get("discovered_facts", []))
    if facts_found > 0:
        return False

    memory.scratchpad["_drift_nudged"] = True
    unused_tools = sorted(_ALL_SEARCH_TOOLS - tools_used)

    agent_logger.warning(
        f"[Drift Detection] iter {iteration}/{max_iterations}: "
        f"tools_used={sorted(tools_used)}, facts=0."
    )

    # Factual and minimal nudge: Just signal the loop state. Do not prescribe
    # "use keyword_search" or emoji . The model already has the description of the tools
    # in the system prompt — if it knows the state (searched X times, 0 facts), it
    # decides by itself whether to change strategy, scale, or abstain.
    #
    # Philosophy: heuristic detection (state) is objective; instruction of
    # correction (action) is overengineering and contaminates the model with opinion.
    state_description = (
        f"tools already tried: {sorted(tools_used)}. tools still available: {unused_tools}. "
        if unused_tools
        else f"all search tools already tried: {sorted(tools_used)}. "
    )
    messages.append(
        {
            "role": "user",
            "content": (
                f"[loop state] {iteration} iterations done, 0 facts extracted so far. "
                f"{state_description}"
                f"Original question: «{query}». "
                f"Decide your next step based on this state."
            ),
        }
    )
    return True

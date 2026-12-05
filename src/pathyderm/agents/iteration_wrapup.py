"""
[Slice 18] Iteration Wrap-up — Extracted from agent_engine.py (Strangler Fig)

Actions executed at the end of each action loop iteration (except when
there is early `break` in success or fatal error:

1. Session checkpoint persistence (SessionPersistence.save_checkpoint)
   via asyncio.to_thread — does not block the main loop.
2. Conditional extension of effective_max_iterations: when a worker
   returned data in the current iteration and we are close to the limit, extends
   1 to allow L2 Merge to process the result in the next shift.
   Cap: never exceed max_iterations + 1 (user config respect).

Force-submit (end of loop) stays inline because it uses `continue`.
"""

import asyncio
import contextlib
import logging
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


async def persist_iteration_checkpoint(
    session_persistence: Any,
    thread_uuid: str,
    namespace: str,
    query: str,
    memory: Any,
    iteration: int,
) -> None:
    """Save session checkpoint via asyncio.to_thread — best-effort."""
    if not session_persistence:
        return
    with contextlib.suppress(Exception):
        await asyncio.to_thread(
            session_persistence.save_checkpoint,
            thread_uuid,
            namespace,
            query,
            dict(memory.scratchpad),
            memory.scratchpad.get("discovered_facts", []),
            memory.scratchpad.get("valid_document_ids", []),
            iteration,
        )


def maybe_extend_max_iterations(
    has_spawn_worker: bool,
    iteration: int,
    effective_max_iterations: int,
    max_iterations: int,
) -> int:
    """Returns new effective_max_iterations (extended or unchanged).

    Extends by 1 when a worker ran close to the limit, respecting the cap
    of max_iterations + 1.
    """
    if not has_spawn_worker:
        return effective_max_iterations
    if iteration < effective_max_iterations - 1:
        return effective_max_iterations
    if effective_max_iterations < max_iterations + 1:
        new_max = effective_max_iterations + 1
        agent_logger.info(
            f"Sub-Agent (worker) returned data close to the limit. Extending max_iterations to {new_max} to allow the Orchestrator's L2 merge."
        )
        return new_max
    agent_logger.warning(
        f"Sub-Agent (worker) tried to extend but hit the cap ({effective_max_iterations} >= {max_iterations} + 1). Respecting the user's limit."
    )
    return effective_max_iterations


def try_force_submit(
    iteration: int,
    max_iterations: int,
    submit_answer_found: bool,
    messages: list,
    tool_results_list: list,
) -> bool:
    """In the last 2 iterations without an accepted submission, force submit_answer.

    Mutates `messages` and `tool_results_list` in-place with aggressive prompts
    telling the LLM to finish now. Returns True when triggered (the caller
    must `continue` in the while loop to skip the standard
    `messages.extend(tool_results_list)` — already extended here).
    """
    if not (iteration >= max_iterations - 1 and not submit_answer_found):
        return False

    agent_logger.warning(f"Iteration {iteration}/{max_iterations}: requesting submit_answer.")
    messages.extend(tool_results_list)
    messages.append(
        {
            "role": "user",
            "content": (
                "You have reached the iteration limit. Call 'submit_answer' now with the "
                "information already collected. If evidence is incomplete, explain what "
                "is missing in the 'answer' field and indicate low confidence. Write a "
                "plain paragraph in the language of the user's question. Start with prose "
                "and cite only sources you found. If the search yielded no evidence, say so."
            ),
        }
    )
    tool_results_list.append(
        {
            "role": "system",
            "content": (
                "Call 'submit_answer' immediately using only the evidence already collected. "
                "Support each factual claim with an [EX] citation, where X is the source ID "
                "provided in the context."
            ),
        }
    )
    return True

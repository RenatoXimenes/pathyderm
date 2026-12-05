"""
[Slice 34] Worker Resilience Patterns — Extracted from worker.py (Strangler Fig)

Two anti-loop mechanisms for the working sub-agent:

    1. DOOM LOOP DETECTION (tool-call agent pattern)
       `detect_and_block_doom_loop` — before running tool_calls, hash
       md5(tool_name:args) and compares to fingerprints already seen. Calls
       identical are blocked with dedicated message, and valid tool_calls
       are filtered. Returns `all_blocked: bool` (caller must `continue`
       in the loop when True).

    2. RECOVERY NUDGE + SCHEMA PRUNING (agent recovery pattern)
       `apply_recovery_nudge` — after parallel gather, account tools that
       returned empty (`_tool_empty_counts`). In ≥2 consecutive failures
       injects nudge. In ≥3 failures, removes `worker_schema` tool
       Non-empty results reset the counter and are
       registered in `_tool_findings` for the "last iteration" hint.

Both functions mutate listas/dicts passed by reference (even
legacy contract) — return only relevant flags.
"""

import hashlib
import logging
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


# Language-agnostic threshold: outputs <80 chars are treated as "no
# result". The previous list of PT-BR phrases ("nenhum documento",
# "não encontrei") was blind to "no results found" in EN and other languages.
# 80 chars is enough to capture any "empty-ish" response
# (short error messages, `[]` replies, "no matches" etc.) without
# needing to enumerate phrases per language.
_EMPTY_RESULT_THRESHOLD_CHARS = 80


def detect_and_block_doom_loop(
    msg_w: Any,
    w_messages: list,
    worker_schema: list,
    tool_call_fingerprints: list,
) -> bool:
    """Detects identical calls and blocks. Returns True when ALL have been blocked.

    - Hash md5 of "tool_name:arguments" compared to known fingerprints.
    - Blocked calls turn role=tool with message and exit msg_w.tool_calls.
    - submit_worker is never fingerprinted/bloqueado.
    - If all have blocked, inject nudge into w_messages and return True.
    """
    doom_blocked_ids: set[str] = set()
    for tc in msg_w.tool_calls:
        if tc.function.name == "submit_worker":
            continue
        fp = hashlib.md5(f"{tc.function.name}:{tc.function.arguments}".encode()).hexdigest()
        if fp in tool_call_fingerprints:
            agent_logger.warning(
                f"[Doom Loop] IDENTICAL call detected: {tc.function.name}"
                f"({tc.function.arguments[:80]}) — blocking"
            )
            doom_blocked_ids.add(tc.id)
        tool_call_fingerprints.append(fp)

    if not doom_blocked_ids:
        return False

    for tc in msg_w.tool_calls:
        if tc.id in doom_blocked_ids:
            w_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "name": tc.function.name,
                    "content": (
                        f"⛔ BLOCKED: You already called {tc.function.name} with these same "
                        f"arguments before. Use a DIFFERENT tool or DIFFERENT arguments."
                    ),
                }
            )

    msg_w.tool_calls = [tc for tc in msg_w.tool_calls if tc.id not in doom_blocked_ids]

    if msg_w.tool_calls:
        return False  # some survived; follow normal execution

    agent_logger.info("[Doom Loop] All tool calls blocked — injecting nudge")
    alt_tools = [
        t["function"]["name"] for t in worker_schema if t["function"]["name"] != "submit_worker"
    ]
    w_messages.append(
        {
            "role": "user",
            "content": (
                f"⚠️ SYSTEM: All your calls were blocked for EXACT REPETITION. "
                f"Change tool or arguments. Available: {', '.join(alt_tools)}. "
                f"If you already have enough data, call submit_worker."
            ),
        }
    )
    return True


def apply_recovery_nudge(
    gathered: list,
    worker_schema: list,
    w_messages: list,
    tool_empty_counts: dict,
    pruned_tools: set,
    tool_findings: list,
) -> None:
    """After gather, adjust schema/nudges based on the success/failure of each tool.

    - ≥2 consecutive empty: injects Recovery Nudge.
    - ≥3 empty: removes the tool from `worker_schema` (prune).
    - Non-empty: reset counter and store in `tool_findings` (used in the final hint).
    """
    # Structured status per tool: counter updated and pruning when
    # required. The final Nudge just REPORTS the objective state (counters,
    # removed tools, tools still available) — the worker decides what to do.
    # Do not prescribe "Change tool" in a specific language.
    pruned_now: list[str] = []

    for _tc, fn, out in gathered:
        if fn == "submit_worker":
            continue
        out_str = str(out).lower()
        is_empty = len(out_str) < _EMPTY_RESULT_THRESHOLD_CHARS

        if is_empty:
            tool_empty_counts[fn] = tool_empty_counts.get(fn, 0) + 1
            if tool_empty_counts[fn] >= 3 and fn not in pruned_tools:
                worker_schema[:] = [t for t in worker_schema if t["function"]["name"] != fn]
                pruned_tools.add(fn)
                pruned_now.append(fn)
                agent_logger.info(
                    f"[Worker Prune] {fn} removed after "
                    f"{tool_empty_counts[fn]} consecutive empty outputs"
                )
        else:
            tool_empty_counts[fn] = 0
            tool_findings.append(f"[{fn}] {str(out)[:150]}")

    # Send structured status if there was recent empty tool (counter ≥ 2)
    repeat_failures = {fn: c for fn, c in tool_empty_counts.items() if c >= 2}
    if repeat_failures or pruned_now:
        alt_tools = sorted(
            t["function"]["name"] for t in worker_schema if t["function"]["name"] != "submit_worker"
        )
        status_parts = []
        if repeat_failures:
            status_parts.append(
                "empty outputs (consecutive count): "
                + ", ".join(f"{fn}={c}" for fn, c in sorted(repeat_failures.items()))
            )
        if pruned_now:
            status_parts.append(f"tools removed from schema: {sorted(pruned_now)}")
        status_parts.append(f"tools still available: {alt_tools}")
        nudge_msg = "[tool status] " + " | ".join(status_parts)
        w_messages.append({"role": "user", "content": nudge_msg})
        agent_logger.info(f"[Recovery Nudge] {nudge_msg[:200]}")

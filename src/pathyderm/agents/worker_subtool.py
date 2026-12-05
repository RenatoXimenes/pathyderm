"""
[Slice 33] Worker Subtool Executor — Extracted from worker.py (Strangler Fig)

Run a tool called by the worker agent within its action loop.
Two modes:

1. `submit_worker` — the worker declared completion; we return the `final_summary`
   as a result (or "FAILURE: No conclusion (empty summary)").

2. Regular tools (read_document, keyword_search, grep_search_db, etc.) —
   delegates to `execute_tool(fn, args, rag, config, ns, query, memory)`,
   emits NDJSON traces via stream_callback, records a profiler span,
   extract document_ids for scratchpad (boundary normalization) and
   compact output at 40k chars max.

Contract: returns `(tc, fn, result_str)` to the worker's iteration stack.
Errors become the string "ERROR in tool {fn}: ..." (no exception propagated).
"""

import json
import logging
import time

from pathyderm.agents.utils import _extract_document_ids

agent_logger = logging.getLogger("PathRAG_Agent")


async def execute_subtool(
    tc,
    rag_instance,
    global_config,
    namespace: str,
    query: str,
    memory,
    stream_callback,
    prof_start,
    prof_end,
    worker_model: str,
    friendly,
) -> tuple:
    """Runs a worker tool. Returns (tc, fn, result_str)."""
    fn = tc.function.name
    argso = json.loads(tc.function.arguments)

    if fn == "submit_worker":
        summary = argso.get("final_summary") or argso.get("summary")
        if not summary:
            summary = f"FAILURE: No conclusion (empty summary). Arguments read: {argso}"
        agent_logger.info(f"[Worker] submit_worker received ({len(summary)} chars)")

        if stream_callback:
            await stream_callback(
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"subagent_tool_{tc.id}",
                            "type": "tool_use",
                            "title": f"Sub-Agent: {friendly(fn)}",
                            "tool": fn,
                            "input": argso,
                            "status": "in_progress",
                            "agent": "Sub-Agent",
                            "depth": 2,
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            await stream_callback(
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"subagent_tool_{tc.id}",
                            "type": "tool_finish",
                            "title": f"Sub-Agent: Completed ({friendly(fn)})",
                            "status": "completed",
                            "agent": "Sub-Agent",
                            "depth": 2,
                            "output": str(summary)[:2000],
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        return tc, fn, summary

    try:
        if stream_callback:
            await stream_callback(
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"subagent_tool_{tc.id}",
                            "type": "tool_use",
                            "title": f"Sub-Agent: {friendly(fn)}",
                            "tool": fn,
                            "input": argso,
                            "status": "in_progress",
                            "agent": "Sub-Agent",
                            "depth": 2,
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

        sp_subtool = prof_start(
            f"Sub-Agent Tool: {friendly(fn)}",
            f"Sub-Agent ({worker_model})",
            fn,
            json.dumps(argso, ensure_ascii=False)[:200],
        )
        from pathyderm.agents.agent_tools import execute_tool

        t0 = time.time()
        out = await execute_tool(
            fn,
            argso,
            rag_instance,
            global_config,
            namespace,
            query,
            memory,
        )
        elapsed = time.time() - t0
        agent_logger.info(
            f"[⏱ Worker Tool] {fn}({json.dumps(argso, ensure_ascii=False)[:80]}) → "
            f"{len(str(out))}c in {elapsed:.3f}s"
        )
        prof_end(sp_subtool, str(out)[:300])
        sp_subtool["input_full"] = json.dumps(argso, ensure_ascii=False)[:500]
        sp_subtool["output_full"] = str(out)[:1000]

        # Canonical ID extraction (boundary normalization)
        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []
        for fid in _extract_document_ids(str(out)):
            if fid not in memory.scratchpad["valid_document_ids"]:
                memory.scratchpad["valid_document_ids"].append(fid)

        out_compacted = str(out)[:40000]

        if stream_callback:
            await stream_callback(
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"subagent_tool_{tc.id}",
                            "type": "tool_finish",
                            "title": f"Sub-Agent: {friendly(fn)} completed",
                            "tool": fn,
                            "status": "completed",
                            "agent": "Sub-Agent",
                            "depth": 2,
                            "output": out_compacted[:2000] if out_compacted else "",
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

        return (tc, fn, out_compacted)
    except Exception as eo:
        err_msg = f"ERROR in tool {fn}: {eo}"
        if stream_callback:
            await stream_callback(
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"subagent_tool_{tc.id}",
                            "type": "tool_finish",
                            "title": f"↳ Sub-Agent: {friendly(fn)} failed",
                            "status": "error",
                            "output": err_msg,
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
        return tc, fn, err_msg

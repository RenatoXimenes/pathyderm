"""
[Slice 23] Parallel Tool Executor — Extracted from agent_engine.py (Strangler Fig)

Runs parallel all non-submit tools planned in the current shift,
respecting a traffic light (concurrent_requests_llm) to not saturate the
As the gather progresses, it drains a `worker_queue` where the
sub-agents publish logs in real time, and pass over via yeld so that the
parent stream NDJSON reach the frontend with low latency.

Default: Creates a `asyncio.Task` for `gather` and loop with `wait_for(0.1s)`
in line, yeld of messages as they arrive. Without this, all logs
the workers would be buffered until the end of the gather.

Returns via out-dict:
    out["gathered_results"]: list[tuple[tc, t_name, compacted_result]]

NOTE: The legacy also declared an inline `_worker_distill_task` that never
was invoked — removed during this slice (dead code).
"""

import asyncio
import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


def _resolve_max_concurrent(global_config: Any) -> int:
    """Read concurrent_requests_llm (3 default), clamp on [1, 10]."""
    if isinstance(global_config, dict):
        raw = global_config.get("concurrent_requests_llm")
    else:
        raw = getattr(global_config, "concurrent_requests_llm", 3)
    try:
        return max(1, min(10, int(raw or 3)))
    except (ValueError, TypeError):
        return 3


async def execute_tasks_parallel(
    tasks: list,
    memory: Any,
    rag_instance: Any,
    namespace: str,
    global_config: Any,
    iteration: int,
    query: str,
    effective_max_iterations: int,
    client: Any,
    prof_start,
    prof_end,
    friendly,
    event_bus: Any,
    resolve_worker_config,
    fast_model_func,
    build_completion_args,
    run_worker_agent,
    get_search_worker_model,
    run_and_format_tool,
    out: dict,
) -> AsyncGenerator[str, None]:
    """Runs `tasks` in parallel with streaming intermediate logs.

    Yields NDJSON of workers as `worker_queue` is drained.
    At the end, `out["gathered_results"]` receives the list of tuples (tc, t_name, result).
    """
    worker_queue: asyncio.Queue = asyncio.Queue()

    async def worker_stream_cb(msg: str) -> None:
        await worker_queue.put(msg)

    max_conc = _resolve_max_concurrent(global_config)
    semaphore = asyncio.Semaphore(max_conc)

    async def rate_limited_task(tc_task, t_name_task, t_args_task, worker_id):
        async with semaphore:
            agent_logger.debug(f"[Worker #{worker_id}] Iniciando {t_name_task}")
            result = await run_and_format_tool(
                tc_inner=tc_task,
                t_name_inner=t_name_task,
                t_args_inner=t_args_task,
                global_config=global_config,
                memory=memory,
                rag_instance=rag_instance,
                namespace=namespace,
                _prof_start=prof_start,
                _prof_end=prof_end,
                _friendly=friendly,
                _event_bus=event_bus,
                iteration=iteration,
                query=query,
                _resolve_worker_config=resolve_worker_config,
                fast_model_func=fast_model_func,
                _build_completion_args=build_completion_args,
                worker_stream_cb=worker_stream_cb,
                run_worker_agent=run_worker_agent,
                max_iterations=effective_max_iterations,
                client=client,
                _get_search_worker_model=get_search_worker_model,
            )
            agent_logger.debug(f"[Worker #{worker_id}] {t_name_task} concluída")
            return result

    async def exec_all_tasks():
        return await asyncio.gather(
            *(
                rate_limited_task(tc_task, t_name_task, t_args_task, idx)
                for idx, (tc_task, t_name_task, t_args_task) in enumerate(tasks)
            )
        )

    sp_gather = prof_start(
        f"Tool Execution (parallel, {len(tasks)} tools)",
        "Orquestrador",
        "tool_gather",
        " | ".join([f"{t[1]}({json.dumps(t[2], ensure_ascii=False)[:60]})" for t in tasks]),
    )
    gather_task = asyncio.create_task(exec_all_tasks())

    # Streaming: drena worker_queue enquanto gather progride
    while not gather_task.done():
        try:
            msg = await asyncio.wait_for(worker_queue.get(), timeout=0.1)
            yield msg
        except TimeoutError:
            pass

    while not worker_queue.empty():
        yield worker_queue.get_nowait()

    gathered_results = gather_task.result()

    results_preview = " | ".join([f"{t[1]}: {len(str(t[2]))}c" for t in gathered_results])
    agent_logger.info(f"[⏱ Orq Gather] {len(gathered_results)} tools → {results_preview[:200]}")
    prof_end(sp_gather, f"{len(gathered_results)} results: {results_preview}")

    out["gathered_results"] = gathered_results

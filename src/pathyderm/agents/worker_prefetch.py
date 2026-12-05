"""
[Slice 32] Worker Prefetch — Extracted from worker.py (Strangler Fig)

When the Orchestrator delegates spawn_worker with `document_ids=[...]`, instead
of letting the worker call `read_document` serially, we do a parallel prefetch
(asyncio.gather) from the DB BEFORE the worker's first LLM call.

Benefits:
- Reduces LLM round-trips (content already embedded in the first message user).
- It prevents the worker from calling `read_document` in serial loop.
- Reading tools come out of schema → model focuses on analysis, not navigation.

Returns (prefetch_ctx: str, trimmed_allowed_tools: list) — the string stays
empty when no doc returns useful content; in this case the tools stay
intact for the worker to follow the normal loop.
"""

import asyncio
import logging
import time

from pathyderm.generation.citations.citation_logging import log_citation_event

agent_logger = logging.getLogger("PathRAG_Agent")


async def prefetch_worker_documents(
    prefetch_doc_ids: list,
    allowed_tools: list,
    rag_instance,
    memory,
) -> tuple[str, list]:
    """Loads BD parallel docs and returns (contexto_xml, allowed_tools_sem_leitura).

    When no doc returns useful content, it returns ("," allowed_tools) —
    Worker follows with normal loop.
    """
    if not prefetch_doc_ids or not (
        "read_document" in allowed_tools or "read_chunk_detail" in allowed_tools
    ):
        return "", allowed_tools

    t_start = time.time()
    agent_logger.info(
        f"[Worker Prefetch] {len(prefetch_doc_ids)} document_ids received — fetching from DB without LLM"
    )

    from pathyderm.agents.agent_tools import (
        _tool_read_chunk_detail,
        _truncate_tool_output,
    )

    async def _fetch_one(doc_id: str):
        try:
            raw = await _tool_read_chunk_detail(
                {
                    "doc_id": doc_id,
                    "limit_chars": 12000,
                    "_register_source": False,
                },
                rag_instance,
                memory,
            )
            return doc_id, _truncate_tool_output(raw, "read_chunk_detail")
        except Exception as e:
            return doc_id, f"[Error reading doc {doc_id}: {e}]"

    prefetch_results = await asyncio.gather(*[_fetch_one(str(did)) for did in prefetch_doc_ids])
    elapsed = time.time() - t_start

    prefetch_parts = []
    for did, content in prefetch_results:
        if content and len(content) > 20:
            prefetch_parts.append(f'<document id="{did}">\n{content}\n</document>')

    if not prefetch_parts:
        agent_logger.warning(
            "[Worker Prefetch] No doc returned useful content — worker will proceed with the normal LLM loop"
        )
        return "", allowed_tools

    prefetch_ctx = "\n\n".join(prefetch_parts)
    agent_logger.info(
        f"[⏱ Worker Prefetch] {len(prefetch_parts)} docs loaded from DB in {elapsed:.3f}s "
        f"({sum(len(c) for _, c in prefetch_results)}c total)"
    )
    log_citation_event(
        "worker_prefetch_complete",
        requested_doc_ids=prefetch_doc_ids,
        loaded_documents=[
            {
                "doc_id": did,
                "content_len": len(content or ""),
                "preview": content,
            }
            for did, content in prefetch_results
        ],
        elapsed_seconds=round(elapsed, 3),
    )

    # Remove reading tools — content is already in context
    trimmed_tools = [
        t
        for t in allowed_tools
        if t not in ("read_document", "read_chunk_detail", "inspect_document")
    ]
    return prefetch_ctx, trimmed_tools

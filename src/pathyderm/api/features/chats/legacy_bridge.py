"""Adapt the standard chat response to the pipeline registry.

The legacy adapter runs the existing query stream. This bridge builds its
resources and encodes the typed events as NDJSON for the UI. It keeps
Started and Final internal to the pipeline.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
    get_pipeline,
)
from pathyderm.pipelines.legacy_adapter import LegacyResources
from pathyderm.pipelines.registry import MODE_LEGACY
from pathyderm.streaming.codecs import to_ndjson_line
from pathyderm.streaming.events import Final, Started


async def kg_query_stream_via_registry(
    query: str,
    *,
    rag: Any,
    history_messages: list[dict],
    global_config: dict[str, Any],
    q_kwargs: dict[str, Any],
    trace_id: str | None = None,
    request_id: str | None = None,
) -> AsyncIterator[str]:
    """Yield the standard chat NDJSON events through the registered adapter."""
    resources = LegacyResources(
        rag=rag,
        global_config=global_config,
        query_param_kwargs=q_kwargs,
    )

    request = PipelineRequest(
        query=query,
        history=history_messages,
        mode=MODE_LEGACY,
        request_id=request_id,
    )

    config = PipelineConfig()  # adapter ignores config; everything comes from LegacyResources

    context = PipelineContext(
        trace_id=trace_id or "unknown",
        request_id=request_id,
        resources={"legacy": resources},
    )

    pipeline = get_pipeline(MODE_LEGACY)

    async for event in pipeline.run(request, config, context):
        # Started/Final are Lifecycle of Pipeline Contract — Current Frontend
        # does not know "v2_started"/"v2_final" and does not need to. Filter keeps
        # wire 100% compatible with calling legacy directly.
        if isinstance(event, (Started, Final)):
            continue
        yield to_ndjson_line(event)

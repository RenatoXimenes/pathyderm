"""Pipeline protocol — unified contract of all technologies of RAG.

Each technology (PathRAG, NaiveRAG, Agent, ProofRAG) implements this interface.
API only sees `Pipeline` — no details of the implementation.

Streaming via `AsyncIterator[PipelineEvent]`. Pipeline MUST issue an event
terminal (`Final` or `Error`) — makes tests/collection easy without inferring EOF.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol, runtime_checkable

from pathyderm.streaming.events import PipelineEvent

from .config import PipelineConfig
from .context import PipelineContext
from .request import PipelineRequest


@runtime_checkable
class Pipeline(Protocol):
    """Pipeline contract.

    Attributes:
        name: stable identifier (e.g. "pathrag", "naive_rag", "agent",
            "proofrag", "legacy"). Used by the registry.

    Methods:
        run(request, config, context): returns AsyncIterator[PipelineEvent].
            Typical `async def` implementation with `yield` (async generator).

    Invariants:
    - Should issue `Started` as first event (useful for observability).
    - Should issue `Final` OR `Error` as the last event.
    - It shall NOT emit after terminal.
    - MUST check `context.cancelled()` at long points (retrieval, LLM stream,
      tool loop). On cancel: emit `Error(message="cancelled", code="cancelled")`
      and return.
    - DO NOT serialize JSON manually — pipeline emits Event, codec wraps.
    """

    name: str

    def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]: ...


async def collect_pipeline(
    pipeline: Pipeline,
    request: PipelineRequest,
    config: PipelineConfig,
    context: PipelineContext,
) -> list[PipelineEvent]:
    """Helper for tests: Collect all pipeline events on a list.

    DO NOT use in production (consume entire stream in memory, loses
    streaming to the UI).
    """
    events: list[PipelineEvent] = []
    async for event in pipeline.run(request, config, context):
        events.append(event)
    return events


async def collect_pipeline_result(
    pipeline: Pipeline,
    request: PipelineRequest,
    config: PipelineConfig,
    context: PipelineContext,
):
    """Helper for tests: collecting + aggregates events in typed `PipelineResult`.

    Convenience over `collect_pipeline`. Returns `PipelineResult` with
    the assembled answer, citations, and error. Import PipelineResult lazily
    to avoid a circular import.
    """
    from .result import PipelineResult

    events = await collect_pipeline(pipeline, request, config, context)
    return PipelineResult.from_events(events)

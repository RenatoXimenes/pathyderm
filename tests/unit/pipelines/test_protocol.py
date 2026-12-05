"""Pipeline protocol + collect helper tests."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
)
from pathyderm.pipelines.protocol import Pipeline, collect_pipeline
from pathyderm.streaming.events import Final, PipelineEvent, Started, TokenDelta


class _MinimalPipeline:
    """Minimal pipeline to exercise protocol contract."""

    name: str = "minimal"

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        yield Started(pipeline_name=self.name, trace_id=context.trace_id)
        yield TokenDelta(content="olá ")
        yield TokenDelta(content="mundo")
        yield Final(answer="olá mundo")


def test_pipeline_protocol_runtime_checkable():
    """Instance with .name + .run() satisfies isintance(p, Pipeline)."""
    p = _MinimalPipeline()
    assert isinstance(p, Pipeline)


@pytest.mark.asyncio
async def test_collect_pipeline_returns_all_events():
    p = _MinimalPipeline()
    request = PipelineRequest(query="teste")
    config = PipelineConfig()
    context = PipelineContext(trace_id="trace-123")

    events = await collect_pipeline(p, request, config, context)

    assert len(events) == 4
    assert isinstance(events[0], Started)
    assert isinstance(events[-1], Final)
    assert events[-1].answer == "olá mundo"


@pytest.mark.asyncio
async def test_pipeline_respects_cancel_token():
    """Pipeline MUST check context.cancelled() at long points."""
    cancelled_event = asyncio.Event()

    class _CancellablePipeline:
        name = "cancellable"

        async def run(self, request, config, context):
            yield Started(pipeline_name=self.name, trace_id=context.trace_id)
            for i in range(10):
                if context.cancelled():
                    return  # For non-issue Final — acceptable behaviour
                yield TokenDelta(content=f"chunk-{i}")
            yield Final(answer="completo")

    p = _CancellablePipeline()
    context = PipelineContext(trace_id="t")

    # Set cancel immediately — should only issue Started
    context.cancel_token.set()
    events = await collect_pipeline(p, PipelineRequest(query="x"), PipelineConfig(), context)
    assert len(events) == 1
    assert isinstance(events[0], Started)

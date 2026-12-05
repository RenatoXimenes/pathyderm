"""Pipelines.middleware tests — Timeout and Metrics."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

import pytest

from pathyderm.pipelines import (
    MetricsMiddleware,
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
    TimeoutMiddleware,
    collect_pipeline,
    with_middleware,
)
from pathyderm.streaming.events import (
    Error,
    Final,
    PipelineEvent,
    Started,
    TokenDelta,
)


# ============================================================================
# Fakes
# ============================================================================
class _FastPipeline:
    """Quick Pipeline — issues Started, 2 tokens, Final in <100ms."""

    name: str = "fast"

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        yield Started(pipeline_name=self.name, trace_id=context.trace_id)
        yield TokenDelta(content="hello ")
        yield TokenDelta(content="world")
        yield Final(answer="hello world")


class _SlowPipeline:
    """Pipeline that respects cancellation. 5 tokens with sleep between them."""

    name: str = "slow"

    def __init__(self, sleep_per_token: float = 0.05) -> None:
        self.sleep_per_token = sleep_per_token

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        yield Started(pipeline_name=self.name, trace_id=context.trace_id)
        for i in range(20):
            if context.cancelled():
                yield Error(message="cancelled by inner", code="cancelled")
                return
            await asyncio.sleep(self.sleep_per_token)
            yield TokenDelta(content=f"tok-{i} ")
        yield Final(answer="done")


# ============================================================================
# TimeoutMiddleware
# ============================================================================
@pytest.mark.asyncio
async def test_timeout_does_not_fire_when_pipeline_fast():
    base = _FastPipeline()
    timed = TimeoutMiddleware(base, seconds=10.0)
    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(timed, PipelineRequest(query="x"), PipelineConfig(), ctx)
    # Pipeline complete fast before the timeout
    assert any(isinstance(e, Final) for e in events)
    assert not any(isinstance(e, Error) for e in events)


@pytest.mark.asyncio
async def test_timeout_cancels_slow_pipeline():
    base = _SlowPipeline(sleep_per_token=0.1)  # 20 tokens × 0.1s = 2s theoretical
    timed = TimeoutMiddleware(base, seconds=0.3)
    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(timed, PipelineRequest(query="x"), PipelineConfig(), ctx)
    # Inner pipeline detected cancelling via cooperative check, issued Error
    error_events = [e for e in events if isinstance(e, Error)]
    assert len(error_events) == 1
    assert error_events[0].code == "cancelled"  # inner usou string literal


@pytest.mark.asyncio
async def test_timeout_invalid_seconds_raises():
    with pytest.raises(ValueError, match="timeout deve ser > 0"):
        TimeoutMiddleware(_FastPipeline(), seconds=0)
    with pytest.raises(ValueError, match="timeout deve ser > 0"):
        TimeoutMiddleware(_FastPipeline(), seconds=-1)


def test_timeout_name_includes_inner_and_seconds():
    timed = TimeoutMiddleware(_FastPipeline(), seconds=30.0)
    assert "fast" in timed.name
    assert "30" in timed.name
    assert "timeout" in timed.name


# ============================================================================
# MetricsMiddleware
# ============================================================================
@pytest.mark.asyncio
async def test_metrics_injects_into_final_metadata():
    """Metrics go inside Final.metadata, not as a separate event."""
    base = _FastPipeline()
    metered = MetricsMiddleware(base)
    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(metered, PipelineRequest(query="x"), PipelineConfig(), ctx)

    last = events[-1]
    assert isinstance(last, Final)
    metrics = last.metadata.get("pipeline_metrics")
    assert metrics is not None
    assert metrics["pipeline_name"] == "fast"
    assert metrics["terminal_ok"] is True
    assert metrics["token_chars"] == len("hello ") + len("world")
    assert metrics["event_counts"]["TokenDelta"] == 2
    assert metrics["event_counts"]["Final"] == 1
    assert metrics["elapsed_ms"] >= 0


@pytest.mark.asyncio
async def test_metrics_marks_terminal_not_ok_on_error():
    class _BrokenPipeline:
        name = "broken"

        async def run(self, request, config, context):
            yield Started(pipeline_name=self.name, trace_id=context.trace_id)
            yield Error(message="boom", code="provider_error")

    metered = MetricsMiddleware(_BrokenPipeline())
    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(metered, PipelineRequest(query="x"), PipelineConfig(), ctx)

    last = events[-1]
    assert isinstance(last, Error)
    assert last.metadata["pipeline_metrics"]["terminal_ok"] is False


@pytest.mark.asyncio
async def test_metrics_excludes_reasoning_tokens_from_chars():
    class _ReasoningPipeline:
        name = "reasoning"

        async def run(self, request, config, context):
            yield Started(pipeline_name=self.name, trace_id=context.trace_id)
            yield TokenDelta(content="<think>internal</think>", reasoning=True)
            yield TokenDelta(content="visible answer")
            yield Final(answer="visible answer")

    metered = MetricsMiddleware(_ReasoningPipeline())
    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(metered, PipelineRequest(query="x"), PipelineConfig(), ctx)

    last = events[-1]
    assert isinstance(last, Final)
    metrics = last.metadata["pipeline_metrics"]
    # Only "visible answer" counts — Reasoning deleted
    assert metrics["token_chars"] == len("visible answer")


@pytest.mark.asyncio
async def test_metrics_preserves_inner_final_metadata():
    """Metrics merges in the existing metadata, doesn't overlap."""

    class _PipelineWithFinalMeta:
        name = "with_meta"

        async def run(self, request, config, context):
            yield Started(pipeline_name=self.name, trace_id=context.trace_id)
            yield Final(answer="x", metadata={"model": "gpt-4o", "tokens": 100})

    metered = MetricsMiddleware(_PipelineWithFinalMeta())
    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(metered, PipelineRequest(query="x"), PipelineConfig(), ctx)

    last = events[-1]
    assert isinstance(last, Final)
    # Inner metadata preservada
    assert last.metadata["model"] == "gpt-4o"
    assert last.metadata["tokens"] == 100
    # Metrics adicionada
    assert "pipeline_metrics" in last.metadata


# ============================================================================
# with_middleware composition
# ============================================================================
@pytest.mark.asyncio
async def test_with_middleware_composes_outer_to_inner():
    """with_middleware(base, m1, m2) → m2 is the most external.

    Metrics → injeta metrics no Final do inner.
    Timeout → sees the Final already metered, does not shoot.
    """
    base = _FastPipeline()
    composed = with_middleware(
        base,
        MetricsMiddleware,
        lambda inner: TimeoutMiddleware(inner, seconds=30.0),
    )

    ctx = PipelineContext(trace_id="t")
    events = await collect_pipeline(composed, PipelineRequest(query="x"), PipelineConfig(), ctx)

    # Last event is Final with injected metrics (coming from MetricsMiddleware
    # interno, passando through TimeoutMiddleware externo)
    assert isinstance(events[-1], Final)
    assert "pipeline_metrics" in events[-1].metadata

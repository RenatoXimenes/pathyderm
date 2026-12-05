"""SmokePipeline tests — deterministic in LLM/DB."""

from __future__ import annotations

import asyncio

import pytest

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
    collect_pipeline_result,
    get_pipeline,
)
from pathyderm.pipelines.smoke import MODE_SMOKE, SmokePipeline
from pathyderm.streaming.events import (
    CitationValidated,
    Final,
    Retrieved,
    Started,
    Status,
)


@pytest.mark.asyncio
async def test_smoke_pipeline_emits_full_event_sequence():
    pipeline = SmokePipeline()
    request = PipelineRequest(query="ping")
    config = PipelineConfig()
    context = PipelineContext(trace_id="t-smoke")

    result = await collect_pipeline_result(pipeline, request, config, context)

    # Expected (minimum) sequence: Started + Thinking + Status + Retrieved
    # + Thinking + TokenDeltaxN + CitationValidated + Final
    assert isinstance(result.events[0], Started)
    assert result.events[0].pipeline_name == "smoke"
    assert result.events[0].trace_id == "t-smoke"

    assert any(isinstance(e, Status) for e in result.events)
    assert any(isinstance(e, Retrieved) for e in result.events)
    assert any(isinstance(e, CitationValidated) for e in result.events)

    assert result.completed is True
    assert isinstance(result.events[-1], Final)


@pytest.mark.asyncio
async def test_smoke_pipeline_default_tokens_assemble_default_answer():
    pipeline = SmokePipeline()
    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        PipelineContext(trace_id="t"),
    )
    # Default tokens "Hello, this is a smoke test response."
    assert "smoke test" in result.answer.lower()
    assert result.token_count == 7  # default tem 7 tokens


@pytest.mark.asyncio
async def test_smoke_pipeline_override_tokens():
    pipeline = SmokePipeline()
    custom_tokens = ["custom ", "tokens ", "here"]
    request = PipelineRequest(
        query="x",
        overrides={"smoke_tokens": custom_tokens},
    )
    result = await collect_pipeline_result(
        pipeline,
        request,
        PipelineConfig(),
        PipelineContext(trace_id="t"),
    )
    assert result.answer == "custom tokens here"
    assert result.token_count == 3


@pytest.mark.asyncio
async def test_smoke_pipeline_invalid_override_falls_back_to_default():
    pipeline = SmokePipeline()
    request = PipelineRequest(
        query="x",
        overrides={"smoke_tokens": "not a list"},  # tipo errado
    )
    result = await collect_pipeline_result(
        pipeline,
        request,
        PipelineConfig(),
        PipelineContext(trace_id="t"),
    )
    # Cai pro default
    assert result.token_count == 7


@pytest.mark.asyncio
async def test_smoke_pipeline_includes_citations_and_usage():
    pipeline = SmokePipeline()
    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        PipelineContext(trace_id="t"),
    )
    assert len(result.citations) == 1
    assert result.citations[0]["label"] == "[E0]"
    assert result.usage["total_tokens"] == 7


@pytest.mark.asyncio
async def test_smoke_pipeline_respects_cancel_token():
    pipeline = SmokePipeline()
    request = PipelineRequest(
        query="x",
        overrides={"smoke_token_delay_s": 0.05},  # 5x0.05s entre tokens
    )
    context = PipelineContext(trace_id="t")

    async def cancel_after_short_delay():
        await asyncio.sleep(0.02)
        context.cancel_token.set()

    cancel_task = asyncio.create_task(cancel_after_short_delay())

    result = await collect_pipeline_result(
        pipeline,
        request,
        PipelineConfig(),
        context,
    )
    await cancel_task
    # Cancelation interrupted before Final
    assert result.completed is False
    assert result.error is not None
    assert result.error.code == "cancelled"


@pytest.mark.asyncio
async def test_smoke_pipeline_token_delay_works():
    """smoke_token_delay_s adiciona sleep entre tokens — runtime aumenta."""
    pipeline = SmokePipeline()
    custom_tokens = ["a", "b", "c"]
    request = PipelineRequest(
        query="x",
        overrides={"smoke_tokens": custom_tokens, "smoke_token_delay_s": 0.05},
    )
    start = asyncio.get_event_loop().time()
    result = await collect_pipeline_result(
        pipeline,
        request,
        PipelineConfig(),
        PipelineContext(trace_id="t"),
    )
    elapsed = asyncio.get_event_loop().time() - start
    # 3 tokens x 0.05s ≥ 0.15s
    assert elapsed >= 0.10
    assert result.completed


def test_smoke_pipeline_auto_registered():
    """Importar pathyderm.pipelines registra "smoke" automaticamente.

    Defensive: other tests (clear_registry) can zero register.
    Reload from smoke module recovers log. We do not check isintance pq
    reload changes the identity class — we checked by type name + duck-type interface.
    """
    import importlib

    import pathyderm.pipelines.smoke as smoke_mod

    importlib.reload(smoke_mod)

    p = get_pipeline(MODE_SMOKE)
    assert p.name == "smoke"
    assert type(p).__name__ == "SmokePipeline"
    assert callable(getattr(p, "run", None))

"""PipelineResult tests — buffered aggregation of events."""

from __future__ import annotations

import dataclasses
from collections.abc import AsyncIterator

import pytest

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
    PipelineResult,
    collect_pipeline_result,
)
from pathyderm.streaming.events import (
    CitationFix,
    CitationValidated,
    Error,
    Final,
    PipelineEvent,
    Started,
    Thinking,
    TokenDelta,
)


# ============================================================================
# from_events — happy paths
# ============================================================================
def test_from_events_concatenates_token_deltas_when_final_empty():
    events = [
        Started(pipeline_name="naive", trace_id="t-1"),
        TokenDelta(content="olá "),
        TokenDelta(content="mundo"),
        Final(answer=""),
    ]
    result = PipelineResult.from_events(events)
    assert result.answer == "olá mundo"
    assert result.token_count == 2
    assert result.completed is True
    assert result.pipeline_name == "naive"
    assert result.trace_id == "t-1"


def test_from_events_uses_final_answer_when_set():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        TokenDelta(content="ignored "),
        Final(answer="resposta final autoritativa"),
    ]
    result = PipelineResult.from_events(events)
    # Final.answer preempts token buffer
    assert result.answer == "resposta final autoritativa"


def test_from_events_skips_reasoning_tokens():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        TokenDelta(content="<think>...</think>", reasoning=True),
        TokenDelta(content="resposta visível"),
        Final(answer=""),
    ]
    result = PipelineResult.from_events(events)
    assert result.answer == "resposta visível"  # Reasoning is not going to answer
    assert result.token_count == 1  # only non-reasoning counts


def test_from_events_with_citations_and_usage():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        TokenDelta(content="texto"),
        Final(
            answer="texto",
            citations=[{"label": "[E0]"}, {"label": "[E1]"}],
            usage={"total_tokens": 100, "cost_usd": "0.0001"},
            metadata={"model": "gpt-4o-mini"},
        ),
    ]
    result = PipelineResult.from_events(events)
    assert len(result.citations) == 2
    assert result.usage["total_tokens"] == 100
    assert result.metadata["model"] == "gpt-4o-mini"


# ============================================================================
# from_events — error paths
# ============================================================================
def test_from_events_with_error_marks_incomplete():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        TokenDelta(content="parcial"),
        Error(message="provider down", code="provider_error"),
    ]
    result = PipelineResult.from_events(events)
    assert result.completed is False
    assert result.error is not None
    assert result.error.message == "provider down"
    assert result.error.code == "provider_error"
    # Answer still has what it streamed before the error
    assert result.answer == "parcial"


def test_from_events_only_started_then_error():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        Error(message="boom", code="config_error"),
    ]
    result = PipelineResult.from_events(events)
    assert result.completed is False
    assert result.error.code == "config_error"
    assert result.answer == ""
    assert result.token_count == 0


def test_from_events_empty_list():
    result = PipelineResult.from_events([])
    assert result.answer == ""
    assert result.completed is False
    assert result.error is None
    assert result.events == []


# ============================================================================
# Helper methods
# ============================================================================
def test_events_of_type_filters_correctly():
    thinking_step = {"id": "x"}
    events = [
        Started(pipeline_name="x", trace_id="t"),
        Thinking(step=thinking_step),
        TokenDelta(content="a"),
        Thinking(step={"id": "y"}),
        Final(answer="a"),
    ]
    result = PipelineResult.from_events(events)
    thinkings = result.events_of_type(Thinking)
    assert len(thinkings) == 2
    assert thinkings[0].step == thinking_step


def test_has_citation_fix():
    events_with = [
        Started(pipeline_name="x", trace_id="t"),
        CitationFix(fixed_text="corrigido"),
        Final(answer=""),
    ]
    events_without = [
        Started(pipeline_name="x", trace_id="t"),
        Final(answer="x"),
    ]
    assert PipelineResult.from_events(events_with).has_citation_fix() is True
    assert PipelineResult.from_events(events_without).has_citation_fix() is False


def test_citation_validation_summary_returns_last():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        CitationValidated(valid_count=3, invalid_count=0),
        TokenDelta(content="x"),
        CitationValidated(valid_count=2, invalid_count=1, issues=["E5 fora"]),
        Final(answer="x"),
    ]
    result = PipelineResult.from_events(events)
    summary = result.citation_validation_summary()
    assert summary is not None
    assert summary.valid_count == 2
    assert summary.invalid_count == 1
    assert "E5 fora" in summary.issues


def test_citation_validation_summary_returns_none_when_no_validation():
    events = [
        Started(pipeline_name="x", trace_id="t"),
        TokenDelta(content="x"),
        Final(answer="x"),
    ]
    result = PipelineResult.from_events(events)
    assert result.citation_validation_summary() is None


# ============================================================================
# collect_pipeline_result helper integration
# ============================================================================
class _MinimalPipeline:
    name: str = "test"

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        yield Started(pipeline_name=self.name, trace_id=context.trace_id)
        yield TokenDelta(content="hello ")
        yield TokenDelta(content="world")
        yield Final(answer="hello world", citations=[{"label": "[E0]"}])


@pytest.mark.asyncio
async def test_collect_pipeline_result_returns_typed_result():
    p = _MinimalPipeline()
    request = PipelineRequest(query="x")
    config = PipelineConfig()
    context = PipelineContext(trace_id="trace-abc")

    result = await collect_pipeline_result(p, request, config, context)

    assert isinstance(result, PipelineResult)
    assert result.answer == "hello world"
    assert result.completed is True
    assert result.pipeline_name == "test"
    assert result.trace_id == "trace-abc"
    assert len(result.citations) == 1
    assert result.token_count == 2


@pytest.mark.asyncio
async def test_collect_pipeline_result_immutability():
    """PipelineResult is frozen — mutations fail. Tests can trust that."""
    p = _MinimalPipeline()
    result = await collect_pipeline_result(
        p, PipelineRequest(query="x"), PipelineConfig(), PipelineContext(trace_id="t")
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.answer = "mutated"  # type: ignore[misc]

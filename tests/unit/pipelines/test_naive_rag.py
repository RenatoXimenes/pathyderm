"""NaiveRagPipeline tests — end-to-end flow with retriever mocked."""

from __future__ import annotations

import pytest

from pathyderm.pipelines import (
    PipelineConfig,
    PipelineContext,
    PipelineRequest,
    collect_pipeline_result,
    get_pipeline,
)
from pathyderm.pipelines.naive_rag import NaiveRagPipeline
from pathyderm.pipelines.registry import MODE_NAIVE_RAG
from pathyderm.schemas.chunk import RetrievedChunk
from pathyderm.schemas.citation import Citation, SourceSpan
from pathyderm.schemas.generation import GeneratedAnswer
from pathyderm.streaming.events import (
    CitationValidated,
    Evidence,
    Final,
    Retrieved,
    Started,
    Thinking,
)


# ============================================================================
# Helpers / fixtures
# ============================================================================
def _chunk(idx: int, text: str = "evidência") -> RetrievedChunk:
    return RetrievedChunk(
        text=text,
        document_id=f"doc-{idx}",
        chunk_id=f"chunk-{idx}",
        score=0.9 - 0.1 * idx,
        source="vector",
        rank=idx,
    )


def _ctx_with_retriever(retriever) -> PipelineContext:
    ctx = PipelineContext(trace_id="t-test")
    ctx.resources["retriever"] = retriever
    return ctx


async def _stub_retriever(query: str, top_k: int) -> list[RetrievedChunk]:
    return [_chunk(i, f"chunk{i} sobre {query}") for i in range(min(3, top_k))]


def _fake_synthesize_answer(monkeypatch, *, abstained=False, text="resposta", citations=None):
    """Replace synthesize_answer with synchronous fake for testing."""

    if citations is None:
        citations = [
            Citation(
                label="[E0]",
                source_span=SourceSpan(
                    chunk_id="chunk-0",
                    document_id="doc-0",
                    start=0,
                    end=10,
                    text="evidência",
                ),
                confidence=1.0,
            )
        ]

    async def fake(question, chunks, trace_id=None, validate_after=True):
        return GeneratedAnswer(
            text=text,
            citations=citations,
            confidence=1.0,
            abstained=abstained,
            trace_id=trace_id or "t",
            metadata={"model": "gpt-4o-mini", "tokens": 100},
        )

    monkeypatch.setattr("pathyderm.generation.synthesis.synthesize_answer", fake)


# ============================================================================
# Happy path
# ============================================================================
@pytest.mark.asyncio
async def test_naive_rag_full_flow(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="quem é maria?"),
        PipelineConfig(top_k_retrieve=5, top_k_synthesis=3),
        ctx,
    )

    # Sequence completa: Started + Thinking(in) + Retrieved + Thinking(done)
    # + Evidence + Thinking(synth in) + Thinking(synth done) + CitationValidated + Final
    assert result.completed is True
    assert isinstance(result.events[0], Started)
    assert isinstance(result.events[-1], Final)

    # Final tem answer + citations + metadata correto
    assert result.answer == "resposta"
    assert len(result.citations) == 1
    assert result.metadata.get("pipeline") == "naive_rag"
    assert result.metadata.get("abstained") is False


@pytest.mark.asyncio
async def test_naive_rag_emits_retrieved_with_source_items(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(top_k_retrieve=3),
        ctx,
    )

    retrieved_events = result.events_of_type(Retrieved)
    assert len(retrieved_events) == 1
    items = retrieved_events[0].source_items
    assert len(items) == 3
    assert all("document_id" in item for item in items)
    assert all("score" in item for item in items)


@pytest.mark.asyncio
async def test_naive_rag_emits_evidence_with_synthesis_chunks(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(top_k_retrieve=10, top_k_synthesis=2),
        ctx,
    )

    evidence_events = result.events_of_type(Evidence)
    assert len(evidence_events) == 1
    # _stub_retriever returns 3 chunks max; synthesis takes top_k_synthesis=2
    assert len(evidence_events[0].chunks) == 2
    assert evidence_events[0].rerank_method is None  # naive: no rerank


@pytest.mark.asyncio
async def test_naive_rag_includes_thinking_steps(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        ctx,
    )

    thinking_events = result.events_of_type(Thinking)
    # 4 thinking events: retrieve in/done + synth in/done
    assert len(thinking_events) == 4
    step_ids = [e.step.get("id") for e in thinking_events]
    assert "naive_retrieve" in step_ids
    assert "naive_synth" in step_ids


# ============================================================================
# Error paths
# ============================================================================
@pytest.mark.asyncio
async def test_naive_rag_error_when_no_retriever():
    pipeline = NaiveRagPipeline()
    ctx = PipelineContext(trace_id="t")  # without a retriever

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        ctx,
    )

    assert result.completed is False
    assert result.error is not None
    assert result.error.code == "config_missing_resource"


@pytest.mark.asyncio
async def test_naive_rag_error_when_retriever_returns_empty(monkeypatch):
    async def empty_retriever(query, top_k):
        return []

    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(empty_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        ctx,
    )

    assert result.completed is False
    assert result.error.code == "validation_no_evidence"


@pytest.mark.asyncio
async def test_naive_rag_error_when_retriever_raises(monkeypatch):
    async def broken_retriever(query, top_k):
        raise RuntimeError("vector store down")

    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(broken_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        ctx,
    )

    assert result.completed is False
    assert result.error.code == "provider_error"
    assert "vector store down" in result.error.message


@pytest.mark.asyncio
async def test_naive_rag_error_when_synthesize_raises(monkeypatch):
    async def broken_synth(question, chunks, trace_id=None, validate_after=True):
        raise RuntimeError("LLM provider exploded")

    monkeypatch.setattr("pathyderm.generation.synthesis.synthesize_answer", broken_synth)

    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        ctx,
    )

    assert result.completed is False
    assert result.error.code == "provider_error"


# ============================================================================
# Cancellation
# ============================================================================
@pytest.mark.asyncio
async def test_naive_rag_respects_cancel_before_retrieve(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)
    ctx.cancel_token.set()  # cancels BEFORE everything

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(),
        ctx,
    )

    assert result.completed is False
    assert result.error.code == "cancelled"


# ============================================================================
# Config respeito
# ============================================================================
@pytest.mark.asyncio
async def test_naive_rag_respects_top_k_synthesis_truncation(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    captured_chunks = []

    async def capturing_synth(question, chunks, trace_id=None, validate_after=True):
        captured_chunks.extend(chunks)
        return GeneratedAnswer(
            text="ok",
            citations=[],
            confidence=1.0,
            abstained=False,
            trace_id="t",
            metadata={},
        )

    monkeypatch.setattr("pathyderm.generation.synthesis.synthesize_answer", capturing_synth)

    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)  # 3 chunks

    await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(top_k_retrieve=10, top_k_synthesis=2),
        ctx,
    )

    # Synthesis receives only top_k_synthesis (2), not full retrieved (3)
    assert len(captured_chunks) == 2


@pytest.mark.asyncio
async def test_naive_rag_skips_citation_validation_when_disabled(monkeypatch):
    _fake_synthesize_answer(monkeypatch)
    pipeline = NaiveRagPipeline()
    ctx = _ctx_with_retriever(_stub_retriever)

    result = await collect_pipeline_result(
        pipeline,
        PipelineRequest(query="x"),
        PipelineConfig(enable_citation_validator=False),
        ctx,
    )

    # CitationValidated event NOT issued when flag false
    cv_events = result.events_of_type(CitationValidated)
    assert len(cv_events) == 0
    assert result.completed is True


# ============================================================================
# Auto-register
# ============================================================================
def test_naive_rag_auto_registered_in_registry():
    """Importar pathyderm.pipelines registra "naive_rag" automaticamente."""
    import importlib

    import pathyderm.pipelines.naive_rag as mod

    importlib.reload(mod)

    p = get_pipeline(MODE_NAIVE_RAG)
    assert p.name == "naive_rag"
    assert type(p).__name__ == "NaiveRagPipeline"

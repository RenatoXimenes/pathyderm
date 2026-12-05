"""Synthesizer v2 tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from pathyderm.generation.synthesis import build_evidence_pack, synthesize_answer
from pathyderm.schemas.chunk import RetrievedChunk
from pathyderm.schemas.llm import LLMResponse


def _chunk(idx: int, text: str = "Conteúdo do trecho relevante.") -> RetrievedChunk:
    return RetrievedChunk(
        text=text,
        document_id=f"doc-{idx}",
        chunk_id=f"chunk-{idx}",
        score=0.9 - 0.1 * idx,
        source="vector",
        rank=idx,
    )


# ============================================================================
# build_evidence_pack
# ============================================================================
def test_build_evidence_pack_orders_by_index():
    chunks = [_chunk(0, "first"), _chunk(1, "second")]
    text, spans = build_evidence_pack(chunks)
    assert "[E0] first" in text
    assert "[E1] second" in text
    assert len(spans) == 2
    assert spans[0].chunk_id == "chunk-0"


def test_build_evidence_pack_truncates_long():
    long_text = "x" * 1500
    chunks = [_chunk(0, long_text)]
    text, _ = build_evidence_pack(chunks)
    assert "..." in text
    assert len(text) < 1500


def test_build_evidence_pack_empty():
    text, spans = build_evidence_pack([])
    assert text == ""
    assert spans == []


# ============================================================================
# synthesize_answer
# ============================================================================
@pytest.mark.asyncio
async def test_synthesize_raises_on_empty_chunks():
    with pytest.raises(ValueError, match="vazia"):
        await synthesize_answer("Quem é Maria?", [])


@pytest.mark.asyncio
async def test_synthesize_raises_on_empty_question():
    with pytest.raises(ValueError, match="vazia"):
        await synthesize_answer("   ", [_chunk(0)])


@pytest.mark.asyncio
async def test_synthesize_happy_path(monkeypatch):
    async def fake_dispatch(req):
        assert req.role == "synthesis"
        assert req.setting_used == "synthesis_model"
        assert "[E0]" in req.messages[1].content
        return LLMResponse(
            text="Maria é a empregada doméstica [E0].",
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=200,
            output_tokens=20,
            latency_ms=300,
            cost_usd=Decimal("0.00005"),
            finish_reason="stop",
            raw_id="x",
        )

    async def fake_validate(answer_text, evidence_pack, trace_id=None, use_llm_judge=True):
        from pathyderm.generation.citations_validator import ValidationResult
        from pathyderm.schemas.citation import Citation

        return ValidationResult(
            is_valid=True,
            valid_citations=[Citation(label="[E0]", source_span=evidence_pack[0], confidence=1.0)],
            invalid_labels=[],
            unsupported_labels=[],
            issues=[],
        )

    monkeypatch.setattr("pathyderm.generation.synthesis.dispatch", fake_dispatch)
    monkeypatch.setattr("pathyderm.generation.synthesis.validate_citations", fake_validate)

    result = await synthesize_answer(
        "Quem é Maria?",
        [_chunk(0, "Maria é a empregada doméstica do empresa.")],
    )
    assert "Maria" in result.text
    assert len(result.citations) == 1
    assert result.abstained is False
    assert result.confidence == 1.0
    assert result.metadata["model"] == "gpt-4o-mini"


@pytest.mark.asyncio
async def test_synthesize_detects_abstain(monkeypatch):
    async def fake_dispatch(req):
        return LLMResponse(
            text="Informação não consta nas evidências fornecidas.",
            provider="openai",
            model="x",
            input_tokens=50,
            output_tokens=10,
            latency_ms=100,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.generation.synthesis.dispatch", fake_dispatch)

    result = await synthesize_answer("?", [_chunk(0)])
    assert result.abstained is True
    assert len(result.citations) == 0  # validate skipped when abstained


@pytest.mark.asyncio
async def test_synthesize_lowers_confidence_on_invalid_citations(monkeypatch):
    async def fake_dispatch(req):
        return LLMResponse(
            text="Resposta com [E5] que nem existe no pack.",
            provider="openai",
            model="x",
            input_tokens=50,
            output_tokens=10,
            latency_ms=100,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    async def fake_validate(answer_text, evidence_pack, trace_id=None, use_llm_judge=True):
        from pathyderm.generation.citations_validator import ValidationResult

        return ValidationResult(
            is_valid=False,
            valid_citations=[],
            invalid_labels=["E5"],
            unsupported_labels=[],
            issues=["E5: índice fora do pack"],
        )

    monkeypatch.setattr("pathyderm.generation.synthesis.dispatch", fake_dispatch)
    monkeypatch.setattr("pathyderm.generation.synthesis.validate_citations", fake_validate)

    result = await synthesize_answer("Q", [_chunk(0)])
    assert result.confidence < 1.0

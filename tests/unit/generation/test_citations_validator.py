"""Citations_validator v2 tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from pathyderm.generation.citations_validator import (
    extract_citation_labels,
    validate_citation_existence,
    validate_citations,
)
from pathyderm.schemas.citation import SourceSpan
from pathyderm.schemas.llm import LLMResponse


# ============================================================================
# Helpers
# ============================================================================
def _span(idx: int, text: str = "evidence text") -> SourceSpan:
    return SourceSpan(
        chunk_id=f"chunk-{idx}",
        document_id=f"doc-{idx}",
        start=0,
        end=len(text),
        text=text,
    )


def _pack(n: int) -> list[SourceSpan]:
    return [_span(i, f"Evidência {i}: conteúdo do trecho {i}") for i in range(n)]


# ============================================================================
# extract_citation_labels
# ============================================================================
def test_extract_labels_basic():
    text = "Como visto em [E0], o caso [E2] confirma."
    assert extract_citation_labels(text) == ["E0", "E2"]


def test_extract_labels_dedupe_in_order():
    text = "[E1] e [E0], depois [E1] de novo."
    assert extract_citation_labels(text) == ["E1", "E0"]


def test_extract_labels_no_match():
    assert extract_citation_labels("Sem citações.") == []


def test_extract_labels_double_digit():
    text = "[E10] [E99]"
    assert extract_citation_labels(text) == ["E10", "E99"]


# ============================================================================
# validate_citation_existence (synthetic)
# ============================================================================
def test_existence_all_valid():
    pack = _pack(3)
    valid, invalid = validate_citation_existence("[E0] [E1] [E2]", pack)
    assert valid == ["E0", "E1", "E2"]
    assert invalid == []


def test_existence_out_of_range():
    pack = _pack(2)
    valid, invalid = validate_citation_existence("[E0] [E5]", pack)
    assert valid == ["E0"]
    assert invalid == ["E5"]


def test_existence_empty_pack():
    valid, invalid = validate_citation_existence("[E0]", [])
    assert valid == []
    assert invalid == ["E0"]


# ============================================================================
# validate_citations (semântico via dispatcher)
# ============================================================================
@pytest.mark.asyncio
async def test_validate_no_judge_when_disabled(monkeypatch):
    pack = _pack(2)
    called = {"dispatch": False}

    async def fake_dispatch(req):
        called["dispatch"] = True
        return LLMResponse(
            text="{}",
            provider="openai",
            model="x",
            input_tokens=1,
            output_tokens=1,
            latency_ms=10,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.generation.citations_validator.dispatch", fake_dispatch)

    result = await validate_citations("Texto com [E0]", pack, use_llm_judge=False)
    assert called["dispatch"] is False
    assert result.is_valid is True
    assert len(result.valid_citations) == 1


@pytest.mark.asyncio
async def test_validate_invalid_label_marks_unhealthy(monkeypatch):
    pack = _pack(2)

    async def fake_dispatch(req):
        return LLMResponse(
            text='{"supported": ["E0"], "unsupported": [], "issues": []}',
            provider="openai",
            model="x",
            input_tokens=10,
            output_tokens=5,
            latency_ms=50,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.generation.citations_validator.dispatch", fake_dispatch)

    result = await validate_citations("Cita [E0] e [E5]", pack)
    assert result.is_valid is False
    assert "E5" in result.invalid_labels
    assert len(result.issues) >= 1


@pytest.mark.asyncio
async def test_validate_judge_marks_unsupported(monkeypatch):
    pack = _pack(3)

    async def fake_dispatch(req):
        assert req.role == "citation_validator"
        return LLMResponse(
            text='{"supported": ["E0"], "unsupported": ["E2"], "issues": ["E2 fala de outra coisa"]}',
            provider="openai",
            model="x",
            input_tokens=100,
            output_tokens=20,
            latency_ms=200,
            cost_usd=Decimal("0.0001"),
            finish_reason="stop",
            raw_id="x",
        )

    monkeypatch.setattr("pathyderm.generation.citations_validator.dispatch", fake_dispatch)

    result = await validate_citations("Texto com [E0] e [E2]", pack)
    assert result.is_valid is False
    assert "E2" in result.unsupported_labels
    # Low confidence for E2
    e2_cit = next(c for c in result.valid_citations if c.label == "[E2]")
    assert e2_cit.confidence < 0.5


@pytest.mark.asyncio
async def test_validate_falls_back_when_judge_fails(monkeypatch):
    pack = _pack(2)

    async def broken_dispatch(req):
        raise RuntimeError("judge api down")

    monkeypatch.setattr("pathyderm.generation.citations_validator.dispatch", broken_dispatch)

    result = await validate_citations("Texto com [E0]", pack)
    # Not raise; only syntactic validation
    assert len(result.valid_citations) == 1
    # Issue records failure
    assert any("semantic" in i.lower() for i in result.issues)

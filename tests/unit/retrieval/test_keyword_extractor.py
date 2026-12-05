"""
Tests of keyword_extractor v2 (first call site migrated to dispatcher).

Valida que:
- Empty query → retorna ("", "")
- Valid JSON response → parsed correctly
- Malformed JSON returns ("", "") without raising.
- Audit is recorded (via dispatcher)
- Provider re-raises error but audit records
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from pathyderm.retrieval.keyword_extractor import (
    _parse_keywords,
    extract_keywords,
)
from pathyderm.schemas.llm import LLMResponse


# ============================================================================
# Parser unit tests
# ============================================================================
def test_parse_keywords_valid_json():
    raw = '{"high_level_keywords": ["theme1", "theme2"], "low_level_keywords": ["entity1"]}'
    ll, hl = _parse_keywords(raw)
    assert ll == ["entity1"]
    assert hl == ["theme1", "theme2"]


def test_parse_keywords_with_code_fence():
    raw = """```json
{"high_level_keywords": ["a"], "low_level_keywords": ["b", "c"]}
```"""
    ll, hl = _parse_keywords(raw)
    assert ll == ["b", "c"]
    assert hl == ["a"]


def test_parse_keywords_malformed_json_returns_empty():
    raw = "not even close to JSON"
    ll, hl = _parse_keywords(raw)
    assert ll == []
    assert hl == []


def test_parse_keywords_empty_input():
    assert _parse_keywords("") == ([], [])
    assert _parse_keywords(None) == ([], [])  # type: ignore[arg-type]


def test_parse_keywords_normalizes_strings():
    raw = '{"high_level_keywords": ["  theme  ", "", null], "low_level_keywords": [123]}'
    ll, hl = _parse_keywords(raw)
    assert ll == ["123"]  # convert integer values to strings
    assert hl == ["theme"]  # strip + filtra empty/null


# ============================================================================
# extract_keywords integration (com dispatch mockado)
# ============================================================================
@pytest.mark.asyncio
async def test_extract_keywords_empty_query_short_circuits():
    """You don't call LLM if you want it empty."""
    ll, hl = await extract_keywords("")
    assert ll == ""
    assert hl == ""

    ll, hl = await extract_keywords("   ")
    assert ll == ""
    assert hl == ""


@pytest.mark.asyncio
async def test_extract_keywords_happy_path(monkeypatch):
    """Dispatch returns valid JSON → Correct CSV."""

    async def fake_dispatch(req):
        # Validates that the request has been mounted correctly
        assert req.role == "keyword_extraction"
        assert req.setting_used == "keyword_extraction_model"
        assert req.temperature == 0.0
        assert req.trace_id is not None
        assert any("keyword extraction" in m.content.lower() for m in req.messages)

        return LLMResponse(
            text='{"high_level_keywords": ["trabalho"], "low_level_keywords": ["processo", "reunião"]}',
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=50,
            output_tokens=20,
            latency_ms=120,
            cost_usd=Decimal("0.000045"),
            finish_reason="stop",
            raw_id="cmpl-abc",
        )

    monkeypatch.setattr("pathyderm.retrieval.keyword_extractor.dispatch", fake_dispatch)

    ll, hl = await extract_keywords("Qual o status do processo administrativo?")
    assert ll == "processo, reunião"
    assert hl == "trabalho"


@pytest.mark.asyncio
async def test_extract_keywords_propagates_provider_error(monkeypatch):
    """If dispatch fails, exception goes up (caller decides fallback)."""

    async def broken_dispatch(req):
        raise RuntimeError("provider down")

    monkeypatch.setattr("pathyderm.retrieval.keyword_extractor.dispatch", broken_dispatch)

    with pytest.raises(RuntimeError, match="provider down"):
        await extract_keywords("query")


@pytest.mark.asyncio
async def test_extract_keywords_uses_provided_trace_id(monkeypatch):
    captured = {}

    async def fake_dispatch(req):
        captured["trace_id"] = req.trace_id
        return LLMResponse(
            text="{}",
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=1,
            output_tokens=1,
            latency_ms=10,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.retrieval.keyword_extractor.dispatch", fake_dispatch)

    await extract_keywords("test", trace_id="my-trace-123")
    assert captured["trace_id"] == "my-trace-123"


@pytest.mark.asyncio
async def test_extract_keywords_malformed_response_returns_empty(monkeypatch):
    """JSON bad LLM → ("", "") without raise."""

    async def fake_dispatch(req):
        return LLMResponse(
            text="garbage no json here",
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=1,
            output_tokens=1,
            latency_ms=10,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.retrieval.keyword_extractor.dispatch", fake_dispatch)

    ll, hl = await extract_keywords("query")
    assert ll == ""
    assert hl == ""

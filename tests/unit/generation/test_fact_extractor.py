"""Fact_extractor v2 tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from pathyderm.generation.fact_extractor import (
    _is_valid_triple,
    _parse_triples,
    extract_fact_triples,
)
from pathyderm.schemas.llm import LLMResponse


# ============================================================================
# _is_valid_triple
# ============================================================================
def test_valid_triple_passes():
    assert _is_valid_triple("Maria", "cargo")


def test_invalid_subject_date():
    assert not _is_valid_triple("05/06/2021", "valor_base")


def test_invalid_subject_v_sa():
    assert not _is_valid_triple("V. Sa.", "cargo")
    assert not _is_valid_triple("vsa", "cargo")


def test_invalid_predicate_generic():
    assert not _is_valid_triple("Maria", "valor1")
    assert not _is_valid_triple("Maria", "item_3")
    assert not _is_valid_triple("Maria", "campo4")
    assert not _is_valid_triple("Maria", "coluna_a")


# ============================================================================
# _parse_triples
# ============================================================================
def test_parse_triples_basic():
    raw = '{"triples": [["Maria", "cargo", "doméstica"], ["Maria", "salario", "1500"]]}'
    out = _parse_triples(raw)
    assert len(out) == 2
    assert out[0] == ("Maria", "cargo", "doméstica")


def test_parse_triples_with_prose_around_json():
    raw = 'Aqui estão as triplas:\n{"triples": [["X", "y", "z"]]}\nFim.'
    assert _parse_triples(raw) == [("X", "y", "z")]


def test_parse_triples_drops_degenerate():
    raw = '{"triples": [["", "y", "z"], ["X", "", "z"], ["X", "y", ""], ["X", "y", "z"]]}'
    out = _parse_triples(raw)
    assert out == [("X", "y", "z")]


def test_parse_triples_drops_too_long():
    long_obj = "x" * 600
    raw = f'{{"triples": [["A", "p", "{long_obj}"], ["A", "p", "ok"]]}}'
    out = _parse_triples(raw)
    assert out == [("A", "p", "ok")]


def test_parse_triples_drops_invalid_pattern():
    raw = '{"triples": [["05/06/2021", "valor1", "x"], ["Maria", "cargo", "y"]]}'
    out = _parse_triples(raw)
    assert out == [("Maria", "cargo", "y")]


def test_parse_triples_no_json():
    assert _parse_triples("não consegui extrair") == []


def test_parse_triples_invalid_shape():
    raw = '{"triples": [["only", "two"]]}'
    assert _parse_triples(raw) == []


def test_parse_triples_missing_key():
    raw = '{"results": [["a", "b", "c"]]}'
    assert _parse_triples(raw) == []


# ============================================================================
# extract_fact_triples
# ============================================================================
@pytest.mark.asyncio
async def test_extract_empty_chunk():
    assert await extract_fact_triples("") == []
    assert await extract_fact_triples("   ") == []


@pytest.mark.asyncio
async def test_extract_happy_path(monkeypatch):
    async def fake_dispatch(req):
        assert req.role == "fact_extraction"
        assert req.setting_used == "fact_extraction_model"
        return LLMResponse(
            text='{"triples": [["Maria", "cargo", "empregada"], ["Maria", "salario", "1500"]]}',
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=300,
            output_tokens=50,
            latency_ms=400,
            cost_usd=Decimal("0.0001"),
            finish_reason="stop",
            raw_id="x",
        )

    monkeypatch.setattr("pathyderm.generation.fact_extractor.dispatch", fake_dispatch)

    triples = await extract_fact_triples("Maria é empregada doméstica com salário de R$1500.")
    assert len(triples) == 2
    assert triples[0] == ("Maria", "cargo", "empregada")


@pytest.mark.asyncio
async def test_extract_falls_back_on_dispatch_error(monkeypatch):
    async def broken_dispatch(req):
        raise RuntimeError("provider down")

    monkeypatch.setattr("pathyderm.generation.fact_extractor.dispatch", broken_dispatch)

    out = await extract_fact_triples("texto qualquer")
    assert out == []


@pytest.mark.asyncio
async def test_extract_truncates_long_chunk(monkeypatch):
    captured = {}

    async def fake_dispatch(req):
        captured["user_content"] = req.messages[1].content
        return LLMResponse(
            text='{"triples": []}',
            provider="openai",
            model="x",
            input_tokens=10,
            output_tokens=5,
            latency_ms=50,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.generation.fact_extractor.dispatch", fake_dispatch)

    huge = "ZZZ" * 5000  # 15000 chars; "Z" does not appear in the template prompt
    await extract_fact_triples(huge, max_chars=1000)
    # User prompt contains only 1000 chars of chunk
    assert captured["user_content"].count("Z") == 1000

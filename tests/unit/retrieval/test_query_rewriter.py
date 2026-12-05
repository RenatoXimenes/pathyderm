"""Query_rewriter v2 tests."""

from __future__ import annotations

from decimal import Decimal

import pytest

from pathyderm.retrieval.query_rewriter import (
    _AMBIGUOUS_PATTERNS,
    _build_history_context,
    _needs_decomposing,
    _needs_rewriting,
    _parse_decomposed,
    decompose_query_for_retrieval,
    rewrite_query_for_retrieval,
)
from pathyderm.schemas.llm import LLMResponse


# ============================================================================
# Heuristics
# ============================================================================
def test_needs_rewriting_no_history():
    assert not _needs_rewriting("Quem é Maria?", [])


def test_needs_rewriting_short_query():
    history = [{"role": "user", "content": "x"}]
    assert _needs_rewriting("ela?", history)
    assert _needs_rewriting("e quanto?", history)


def test_needs_rewriting_pronoun():
    history = [{"role": "user", "content": "x"}]
    assert _needs_rewriting("Como ela trabalha em sua empresa?", history)


def test_needs_rewriting_no_pronoun_long_query():
    history = [{"role": "user", "content": "x"}]
    assert not _needs_rewriting("Quais são os fundamentos jurídicos para a homologação?", history)


def test_ambiguous_pattern_matches_pt():
    assert _AMBIGUOUS_PATTERNS.search("eles fizeram")
    assert _AMBIGUOUS_PATTERNS.search("dessa forma")  # dess[ea]s?
    assert _AMBIGUOUS_PATTERNS.search("conte mais")
    assert _AMBIGUOUS_PATTERNS.search("isso")
    assert _AMBIGUOUS_PATTERNS.search("e quanto custa")


# ============================================================================
# History context
# ============================================================================
def test_build_history_context_truncates_long_messages():
    history = [
        {"role": "user", "content": "x" * 800},
        {"role": "assistant", "content": "y" * 100},
    ]
    out = _build_history_context(history)
    assert "Usuário: " in out
    assert "Assistente: " in out
    assert "..." in out  # truncamento


def test_build_history_context_max_turns():
    history = [{"role": "user", "content": str(i)} for i in range(20)]
    out = _build_history_context(history, max_turns=3)
    # It should only contain the last 3
    assert "17" in out
    assert "18" in out
    assert "19" in out
    assert "0" not in out


# ============================================================================
# rewrite_query_for_retrieval
# ============================================================================
@pytest.mark.asyncio
async def test_rewrite_skips_when_no_history():
    out = await rewrite_query_for_retrieval("ela é boa?", [])
    assert out == "ela é boa?"


@pytest.mark.asyncio
async def test_rewrite_skips_when_no_pronoun(monkeypatch):
    history = [{"role": "user", "content": "x"}]
    out = await rewrite_query_for_retrieval(
        "Quais são os fundamentos jurídicos exatos do caso?", history
    )
    assert "fundamentos" in out


@pytest.mark.asyncio
async def test_rewrite_happy_path(monkeypatch):
    async def fake_dispatch(req):
        assert req.role == "query_rewrite"
        assert req.setting_used == "query_rewrite_model"
        return LLMResponse(
            text="Quais informações adicionais existem sobre Maria?",
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=50,
            output_tokens=15,
            latency_ms=100,
            cost_usd=Decimal("0.00003"),
            finish_reason="stop",
            raw_id="x",
        )

    monkeypatch.setattr("pathyderm.retrieval.query_rewriter.dispatch", fake_dispatch)

    history = [
        {"role": "user", "content": "Quem é Maria?"},
        {"role": "assistant", "content": "Maria é a empregada doméstica..."},
    ]
    out = await rewrite_query_for_retrieval("o que mais sabe sobre ela?", history)
    assert "Maria" in out


@pytest.mark.asyncio
async def test_rewrite_falls_back_on_dispatch_error(monkeypatch):
    """If LLM fails, it returns original (graceful) query."""

    async def broken_dispatch(req):
        raise RuntimeError("provider down")

    monkeypatch.setattr("pathyderm.retrieval.query_rewriter.dispatch", broken_dispatch)

    history = [{"role": "user", "content": "x"}]
    out = await rewrite_query_for_retrieval("e ela?", history)
    assert out == "e ela?"


@pytest.mark.asyncio
async def test_rewrite_strips_prefix_echo(monkeypatch):
    """Se LLM ecoar 'Pergunta reformulada:', strip."""

    async def fake_dispatch(req):
        return LLMResponse(
            text="Pergunta reformulada: Quem trabalha na empresa X?",
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=10,
            output_tokens=5,
            latency_ms=50,
            cost_usd=None,
            finish_reason="stop",
            raw_id="x",
        )

    monkeypatch.setattr("pathyderm.retrieval.query_rewriter.dispatch", fake_dispatch)

    history = [{"role": "user", "content": "x"}]
    out = await rewrite_query_for_retrieval("ela?", history)
    assert out == "Quem trabalha na empresa X?"
    assert not out.lower().startswith("pergunta")


# ============================================================================
# decompose: heuristic
# ============================================================================
def test_needs_decomposing_short_query():
    assert not _needs_decomposing("ola")


def test_needs_decomposing_complex_pattern():
    assert _needs_decomposing("Compare lucro da empresa X e Y")
    assert _needs_decomposing("Qual a diferença entre A e B?")
    assert _needs_decomposing("Quais os prós e contras dessa decisão?")


def test_needs_decomposing_and_operator():
    assert _needs_decomposing("Quais os direitos do solicitante e do empresa?")


def test_needs_decomposing_simple_long():
    assert not _needs_decomposing("Qual o nome da empresa do solicitante?")


# ============================================================================
# decompose: parser
# ============================================================================
def test_parse_decomposed_basic():
    raw = '["Lucro da X em 2023", "Lucro da Y em 2023"]'
    assert _parse_decomposed(raw) == ["Lucro da X em 2023", "Lucro da Y em 2023"]


def test_parse_decomposed_with_code_fence():
    raw = '```json\n["a", "b", "c"]\n```'
    assert _parse_decomposed(raw) == ["a", "b", "c"]


def test_parse_decomposed_truncates_to_3():
    raw = '["a", "b", "c", "d", "e"]'
    assert _parse_decomposed(raw) == ["a", "b", "c"]


def test_parse_decomposed_empty():
    assert _parse_decomposed("") == []
    assert _parse_decomposed("não é JSON") == []


# ============================================================================
# decompose: end-to-end
# ============================================================================
@pytest.mark.asyncio
async def test_decompose_skips_simple_query():
    out = await decompose_query_for_retrieval("Qual o nome do solicitante?")
    assert out == ["Qual o nome do solicitante?"]


@pytest.mark.asyncio
async def test_decompose_happy_path(monkeypatch):
    async def fake_dispatch(req):
        assert req.role == "query_decompose"
        assert req.setting_used == "query_rewrite_model"
        return LLMResponse(
            text='["Lucro X em 2023", "Lucro Y em 2023"]',
            provider="openai",
            model="gpt-4o-mini",
            input_tokens=80,
            output_tokens=20,
            latency_ms=120,
            cost_usd=Decimal("0.00004"),
            finish_reason="stop",
            raw_id="x",
        )

    monkeypatch.setattr("pathyderm.retrieval.query_rewriter.dispatch", fake_dispatch)

    out = await decompose_query_for_retrieval("Compare lucro de X e Y em 2023")
    assert len(out) == 2
    assert "X" in out[0]
    assert "Y" in out[1]


@pytest.mark.asyncio
async def test_decompose_falls_back_on_dispatch_error(monkeypatch):
    async def broken_dispatch(req):
        raise RuntimeError("provider down")

    monkeypatch.setattr("pathyderm.retrieval.query_rewriter.dispatch", broken_dispatch)

    q = "Compare A e B"
    out = await decompose_query_for_retrieval(q)
    assert out == [q]


@pytest.mark.asyncio
async def test_decompose_falls_back_on_invalid_json(monkeypatch):
    async def fake_dispatch(req):
        return LLMResponse(
            text="não consegui decompor",
            provider="openai",
            model="x",
            input_tokens=10,
            output_tokens=5,
            latency_ms=50,
            cost_usd=None,
            finish_reason="stop",
            raw_id=None,
        )

    monkeypatch.setattr("pathyderm.retrieval.query_rewriter.dispatch", fake_dispatch)

    q = "Compare A e B"
    out = await decompose_query_for_retrieval(q)
    assert out == [q]

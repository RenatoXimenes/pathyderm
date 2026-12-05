"""
Tests for the conversational query rewriting module (query_rewriter.py).
Tests the heuristic detection and rewriting logic.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathyderm.retrieval.query_rewriter import (
    _build_history_context,
    _needs_rewriting,
    rewrite_query_for_retrieval,
)

# =============================================================================
# Tests for _needs_rewriting heuristic
# =============================================================================


class TestNeedsRewriting:
    def test_empty_history_returns_false(self):
        assert _needs_rewriting("o que mais vc sabe sobre ela?", []) is False

    def test_short_query_with_history_returns_true(self):
        history = [{"role": "user", "content": "quem é a solicitante?"}]
        assert _needs_rewriting("e o empresa?", history) is True

    def test_pronoun_ela_detected(self):
        history = [{"role": "user", "content": "quem é ela?"}]
        assert _needs_rewriting("o que mais vc sabe sobre ela?", history) is True

    def test_pronoun_dele_detected(self):
        history = [{"role": "user", "content": "quem é ele?"}]
        assert _needs_rewriting("qual a idade dele?", history) is True

    def test_pronoun_isso_detected(self):
        history = [{"role": "user", "content": "o que é isso?"}]
        assert _needs_rewriting("me fale mais sobre isso", history) is True

    def test_fale_mais_detected(self):
        history = [{"role": "user", "content": "quem é a parte?"}]
        assert _needs_rewriting("me fale mais sobre a situação", history) is True

    def test_self_contained_query_not_flagged(self):
        history = [{"role": "user", "content": "quem é a solicitante?"}]
        # This is long and specific enough
        result = _needs_rewriting(
            "Qual o endereço comercial da empresa ABC Ltda na cidade de São Paulo?",
            history,
        )
        assert result is False

    def test_english_pronouns_detected(self):
        history = [{"role": "user", "content": "who is the plaintiff?"}]
        assert _needs_rewriting("what else do you know about her?", history) is True

    def test_conte_mais_detected(self):
        history = [{"role": "user", "content": "quem é?"}]
        assert _needs_rewriting("conte mais", history) is True


# =============================================================================
# Tests for _build_history_context
# =============================================================================


class TestBuildHistoryContext:
    def test_empty_history(self):
        assert _build_history_context([]) == ""

    def test_basic_history(self):
        history = [
            {"role": "user", "content": "Quem é a solicitante?"},
            {"role": "assistant", "content": "A solicitante é Maria Silva."},
        ]
        result = _build_history_context(history)
        assert "Usuário: Quem é a solicitante?" in result
        assert "Assistente: A solicitante é Maria Silva." in result

    def test_truncates_long_messages(self):
        history = [
            {"role": "user", "content": "x" * 1000},
        ]
        result = _build_history_context(history)
        assert len(result) < 600
        assert result.endswith("...")

    def test_respects_max_turns(self):
        history = [{"role": "user", "content": f"msg {i}"} for i in range(20)]
        result = _build_history_context(history, max_turns=3)
        lines = result.strip().split("\n")
        assert len(lines) == 3


# =============================================================================
# Tests for rewrite_query_for_retrieval
# =============================================================================


class TestRewriteQuery:
    @pytest.mark.asyncio
    async def test_no_history_returns_original(self):
        result = await rewrite_query_for_retrieval(
            query="Quem é a solicitante?",
            history_messages=[],
        )
        assert result == "Quem é a solicitante?"

    @pytest.mark.asyncio
    async def test_self_contained_query_returns_original(self):
        """A self-contained query with no ambiguous references should pass through."""
        result = await rewrite_query_for_retrieval(
            query="Qual o endereço comercial da empresa ABC Ltda na cidade de São Paulo segundo os documentos?",
            history_messages=[{"role": "user", "content": "busca simples"}],
        )
        assert (
            result
            == "Qual o endereço comercial da empresa ABC Ltda na cidade de São Paulo segundo os documentos?"
        )

    @pytest.mark.asyncio
    async def test_no_llm_returns_original(self):
        """When no LLM is available, should return original query gracefully."""
        result = await rewrite_query_for_retrieval(
            query="o que mais?",
            history_messages=[{"role": "user", "content": "quem é a solicitante?"}],
            llm_func=None,
            global_config={},
        )
        assert result == "o que mais?"

    @pytest.mark.asyncio
    async def test_with_mock_llm(self):
        """When LLM returns a valid rewrite, the rewritten query should be used."""

        async def mock_llm(prompt, **kwargs):
            return "Quais informações adicionais existem sobre a solicitante Maria Silva?"

        result = await rewrite_query_for_retrieval(
            query="o que mais vc sabe sobre ela?",
            history_messages=[
                {"role": "user", "content": "Quem é a solicitante?"},
                {
                    "role": "assistant",
                    "content": "A solicitante é Maria Silva, nascida em 01/01/1990.",
                },
            ],
            llm_func=mock_llm,
            global_config={},
        )
        assert "Luiza" in result or "solicitante" in result

    @pytest.mark.asyncio
    async def test_llm_failure_returns_original(self):
        """When LLM fails, should gracefully return the original query."""

        async def failing_llm(prompt, **kwargs):
            raise RuntimeError("LLM timeout")

        result = await rewrite_query_for_retrieval(
            query="e sobre ela?",
            history_messages=[{"role": "user", "content": "quem é?"}],
            llm_func=failing_llm,
            global_config={},
        )
        assert result == "e sobre ela?"

    @pytest.mark.asyncio
    async def test_llm_returns_answer_instead_of_rewrite(self):
        """When LLM answers the question instead of rewriting, should discard."""

        async def verbose_llm(prompt, **kwargs):
            return "A solicitante Maria Silva nasceu em 01/01/1990 na cidade de Recife. Ela trabalhou como enfermeira no Hospital XYZ por 10 anos antes de entrar com o processo administrativo contra a empresa ABC Ltda. O processo trata de questões salariais e condições de trabalho inadequadas que ela enfrentou durante todo período de contrato."

        result = await rewrite_query_for_retrieval(
            query="fale mais",
            history_messages=[{"role": "user", "content": "quem é a solicitante?"}],
            llm_func=verbose_llm,
            global_config={},
        )
        # Should discard the long answer and keep original
        assert result == "fale mais"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])

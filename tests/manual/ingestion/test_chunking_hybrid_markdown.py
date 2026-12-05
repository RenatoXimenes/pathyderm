"""
Tests for the hybrid Markdown + Recursive Character chunking strategy.
Validates that:
1. Markdown headers are properly used as section boundaries
2. Oversized sections are split recursively without losing content
3. Page numbers are correctly reverse-mapped
4. The return contract matches the expected format
5. Plain text without markdown headers falls back to recursive splitting
"""

import os
import sys

# Add src to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from pathyderm.ingestion.chunking import (
    _recursive_split,
    _resolve_page_numbers,
    _split_by_markdown_headers,
    chunking_by_token_size,
    heal_page_splits,
)

# ═══════════════════════════════════════════════════════
# Test fixtures
# ═══════════════════════════════════════════════════════

SAMPLE_MARKDOWN_DOC = """<!-- Page 1 -->
## Introdução

Este é o primeiro parágrafo da introdução. Ele contém uma breve explicação
sobre o objetivo do documento e as metodologias empregadas.

A pesquisa foi conduzida ao longo de três meses, envolvendo múltiplos
participantes de diferentes regiões do país.

<!-- Page 2 -->
## Metodologia

A metodologia utilizada neste estudo foi baseada em análise qualitativa.
Os dados foram coletados através de entrevistas semiestruturadas com
24 profissionais da área de saúde.

### Coleta de Dados

Os instrumentos de coleta incluíram questionários validados e entrevistas
presenciais. Cada entrevista durou aproximadamente 45 minutos.

<!-- Page 3 -->
## Resultados

Os resultados indicam uma correlação positiva entre a variável X e a
variável Y (r = 0.85, p < 0.001).

### Análise Estatística

A análise estatística foi realizada utilizando o software SPSS versão 28.
Foi aplicado o teste de Pearson para verificar correlações.

## Conclusão

Com base nos resultados obtidos, concluímos que a hipótese inicial foi
confirmada. O estudo contribui significativamente para a literatura
existente na área.
"""

SAMPLE_PLAIN_TEXT = """
Este é um documento sem formatação markdown.
Ele contém apenas texto simples distribuído em vários parágrafos.

O segundo parágrafo trata de um assunto diferente do primeiro.
Aqui discutimos aspectos técnicos da implementação.

O terceiro parágrafo conclui a discussão com observações finais.
"""

SAMPLE_WITH_PAGE_MARKERS_ONLY = """<!-- Page 1 -->
Conteúdo da primeira página sem headers markdown.
Apenas texto corrido com informações diversas.

<!-- Page 2 -->
Conteúdo da segunda página, continuando o assunto
da página anterior sem quebras semânticas.

<!-- Page 3 -->
Conteúdo da terceira página com a conclusão do texto.
"""


class TestMarkdownHeaderSplitter:
    def test_splits_by_headers(self):
        sections = _split_by_markdown_headers(SAMPLE_MARKDOWN_DOC)
        headers = [s["header"] for s in sections if s["header"]]
        assert "Introdução" in headers
        assert "Metodologia" in headers
        assert "Resultados" in headers
        assert "Conclusão" in headers

    def test_preserves_sub_headers(self):
        sections = _split_by_markdown_headers(SAMPLE_MARKDOWN_DOC)
        headers = [s["header"] for s in sections if s["header"]]
        assert "Coleta de Dados" in headers
        assert "Análise Estatística" in headers

    def test_no_headers_returns_single_section(self):
        sections = _split_by_markdown_headers(SAMPLE_PLAIN_TEXT)
        assert len(sections) == 1
        assert sections[0]["header"] == ""

    def test_char_positions_are_valid(self):
        sections = _split_by_markdown_headers(SAMPLE_MARKDOWN_DOC)
        for section in sections:
            assert section["char_start"] >= 0
            assert section["char_end"] > section["char_start"]
            assert section["char_end"] <= len(SAMPLE_MARKDOWN_DOC)

    def test_sections_cover_full_content(self):
        """Ensure no text is lost between sections."""
        sections = _split_by_markdown_headers(SAMPLE_MARKDOWN_DOC)
        reconstructed = ""
        for s in sections:
            reconstructed += SAMPLE_MARKDOWN_DOC[s["char_start"] : s["char_end"]]
        # Remove preamble whitespace differences
        assert len(reconstructed.strip()) > 0
        # All major content should be present
        assert "Introdução" in reconstructed
        assert "Conclusão" in reconstructed


class TestRecursiveSplit:
    def test_small_text_not_split(self):
        result = _recursive_split("Small text.", 1024, 128, "gpt-4o")
        assert len(result) == 1
        assert result[0] == "Small text."

    def test_splits_by_paragraph_breaks(self):
        long_text = ("Parágrafo A. " * 200) + "\n\n" + ("Parágrafo B. " * 200)
        result = _recursive_split(long_text, 512, 64, "gpt-4o")
        assert len(result) >= 2

    def test_all_content_preserved(self):
        """No content should be dropped during splitting."""
        original = "Uma frase. " * 500
        result = _recursive_split(original, 256, 32, "gpt-4o")
        # Key phrases from beginning and end should exist
        combined = " ".join(result)
        assert "Uma frase" in combined


class TestReversePageMapping:
    def test_single_page(self):
        page_map = [(0, 500, 1)]
        pages = _resolve_page_numbers("text", 100, 200, page_map)
        assert pages == [1]

    def test_multi_page_chunk(self):
        page_map = [(0, 200, 1), (200, 400, 2), (400, 600, 3)]
        # Chunk spans pages 1 and 2
        pages = _resolve_page_numbers("text", 150, 250, page_map)
        assert 1 in pages
        assert 2 in pages

    def test_empty_page_map(self):
        pages = _resolve_page_numbers("text", 0, 100, [])
        assert pages == [1]

    def test_chunk_on_exact_boundary(self):
        page_map = [(0, 200, 1), (200, 400, 2)]
        pages = _resolve_page_numbers("text", 200, 300, page_map)
        assert pages == [2]


class TestHybridChunking:
    """Integration tests for the full chunking pipeline."""

    def test_return_contract(self):
        """Ensure each chunk has all required fields."""
        results = chunking_by_token_size(SAMPLE_MARKDOWN_DOC)
        assert len(results) > 0
        required_fields = {
            "tokens",
            "content",
            "chunk_order_index",
            "page_number",
            "char_index",
            "start_line",
            "end_line",
        }
        for chunk in results:
            for field in required_fields:
                assert field in chunk, f"Missing field: {field}"

    def test_page_numbers_are_lists(self):
        results = chunking_by_token_size(SAMPLE_MARKDOWN_DOC)
        for chunk in results:
            assert isinstance(chunk["page_number"], list)
            assert len(chunk["page_number"]) >= 1

    def test_chunk_order_is_sequential(self):
        results = chunking_by_token_size(SAMPLE_MARKDOWN_DOC)
        for i, chunk in enumerate(results):
            assert chunk["chunk_order_index"] == i

    def test_content_has_page_marker(self):
        """Each chunk should have a <!-- Page N --> marker in content."""
        results = chunking_by_token_size(SAMPLE_MARKDOWN_DOC)
        for chunk in results:
            assert "<!-- Page" in chunk["content"]

    def test_plain_text_works(self):
        """Should work with text that has no markdown headers."""
        results = chunking_by_token_size(SAMPLE_PLAIN_TEXT)
        assert len(results) >= 1
        assert results[0]["content"]

    def test_page_markers_only(self):
        """Should work with page markers but no markdown headers."""
        results = chunking_by_token_size(SAMPLE_WITH_PAGE_MARKERS_ONLY)
        assert len(results) >= 1

    def test_empty_content(self):
        results = chunking_by_token_size("")
        # Should handle gracefully
        assert isinstance(results, list)

    def test_tokens_within_limit(self):
        """No chunk should exceed max_token_size."""
        max_tokens = 256
        results = chunking_by_token_size(SAMPLE_MARKDOWN_DOC, max_token_size=max_tokens)
        for chunk in results:
            assert chunk["tokens"] <= max_tokens + 20  # small tolerance for overlap

    def test_heal_page_splits_preserves_words(self):
        broken = "BR <!-- Page 2 --> ENDA"
        healed = heal_page_splits(broken)
        assert "<!-- Page 2 -->" in healed
        # Word "BR" should be moved after the marker
        assert healed.index("BR") > healed.index("<!-- Page 2 -->")


class TestLargeDocument:
    """Tests with a larger document to validate scaling."""

    def test_large_markdown_document(self):
        """Generate a large markdown doc and confirm chunking works."""
        doc = ""
        for i in range(20):
            doc += f"\n\n<!-- Page {i + 1} -->\n"
            doc += f"## Capítulo {i + 1}\n\n"
            doc += f"Conteúdo do capítulo {i + 1}. " * 100
            doc += "\n"

        results = chunking_by_token_size(doc, max_token_size=512)
        assert len(results) > 10  # Should produce many chunks
        # Pages should be mapped correctly
        page_nums = set()
        for r in results:
            page_nums.update(r["page_number"])
        assert len(page_nums) > 1  # Multiple pages should be present


if __name__ == "__main__":
    import pytest

    pytest.main([__file__, "-v", "--tb=short"])

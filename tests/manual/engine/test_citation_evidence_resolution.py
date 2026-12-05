import asyncio

from pathyderm.agents.utils import _resolve_evidence_ids
from pathyderm.generation.citation_validator import validate_and_fix_citations
from pathyderm.generation.citations.source_registry import SourceRegistry


def test_validate_and_fix_resolves_agent_evidence_ids_from_sources():
    async def _run():
        sources = [
            {
                "evidence_id": 11,
                "id": "2500",
                "citation_id": "2500",
                "document_id": 2500,
                "page_number": 1,
                "start_line": 2,
                "end_line": 50,
                "content": (
                    "[ln:3] ## CARTA DE PREPOSTO\n"
                    "[ln:5] By this letter, I appoint as representatives of Acme Health Institute - AHI, registered under CNPJ 00.000.000/0000-00."
                ),
            }
        ]

        response = "- **CNPJ**: 00.000.000/0000-00 [E11|ln:5]"
        fixed, corrections, metrics = await validate_and_fix_citations(response, sources)

        assert "[id_doc:2500|pag:1|ln:5]" in fixed
        assert metrics["removed_citations"] == 0
        assert not any(c.get("status") == "removed_invalid" for c in corrections)

    asyncio.run(_run())


def test_line_reanchor_prefers_exact_cpf_line_over_heading():
    async def _run():
        sources = [
            {
                "id": "2500",
                "citation_id": "2500",
                "page_number": 1,
                "start_line": 2,
                "end_line": 50,
                "content": (
                    "[ln:3] ## CARTA DE PREPOSTO\n"
                    "[ln:5] Por meio da presente, nomeio como prepostos do Instituto.\n"
                    "[ln:7] - João Silva, brasileiro, inscrito no CPF n° 000.000.000-00;"
                ),
            }
        ]

        response = "- **Preposto**: João Silva (CPF: 000.000.000-00) [id_doc:2500|pag:1]"
        fixed, corrections, _ = await validate_and_fix_citations(response, sources)

        assert "[id_doc:2500|pag:1|ln:3-7]" in fixed or "[id_doc:2500|pag:1|ln:7]" in fixed
        assert "[id_doc:2500|pag:1|ln:3]" not in fixed
        assert any(c.get("status") == "line_reanchor" for c in corrections)

    asyncio.run(_run())


def test_validate_and_fix_collapses_broad_and_narrow_adjacent_same_doc_citations():
    async def _run():
        sources = [
            {
                "id": "2500",
                "citation_id": "2500",
                "page_number": 1,
                "start_line": 2,
                "end_line": 50,
                "content": (
                    "[ln:3] ## CARTA DE PREPOSTO\n"
                    "[ln:5] By this letter, I appoint as representatives of Acme Health Institute - AHI, registered under CNPJ 00.000.000/0000-00."
                ),
            }
        ]

        response = (
            "- **CNPJ**: 00.000.000/0000-00 [id_doc:2500|pag:1|ln:2-50] [id_doc:2500|pag:1|ln:5]"
        )
        fixed, _, _ = await validate_and_fix_citations(response, sources)

        assert fixed.count("[id_doc:2500") == 1
        assert "[id_doc:2500|pag:1|ln:5]" in fixed

    asyncio.run(_run())


def test_resolve_evidence_ids_emits_ui_safe_chunk_id_and_converts_relative_line():
    registry = SourceRegistry()
    registry.add(
        document_id="doc-253::p23::c56_56",
        full_doc_id="doc-253::p23::c56",
        chunk_id="doc-253::p23::c56",
        filename="BG-071-17abr2026.pdf",
        start_line=1553,
        end_line=1597,
    )

    fixed = _resolve_evidence_ids("Achado [E0|ln:5]", registry)

    assert "[id_doc:doc-253_p23_c56_56|ln:1557]" in fixed
    assert "::" not in fixed

    fixed_range = _resolve_evidence_ids("Achado [E0|ln:5-7]", registry)
    assert "[id_doc:doc-253_p23_c56_56|ln:1557-1559]" in fixed_range


def test_validate_and_fix_normalizes_legacy_chunk_id_tags_with_colons():
    async def _run():
        sources = [
            {
                "id": "doc-253::p23::c56_56",
                "citation_id": "doc-253::p23::c56_56",
                "full_doc_id": "doc-253::p23::c56",
                "page_number": 23,
                "start_line": 1553,
                "end_line": 1597,
                "content": "[ln:1557] The standing committee on public policy met on Tuesday.",
            }
        ]

        fixed, _, metrics = await validate_and_fix_citations(
            "The document mentions the standing committee [id_doc:doc-253::p23::c56_56].",
            sources,
        )

        assert "[id_doc:doc-253_p23_c56_56|pag:23" in fixed
        assert "::" not in fixed
        assert metrics["removed_citations"] == 0

    asyncio.run(_run())


def test_line_reanchor_can_use_validation_content_to_reach_other_page_of_same_doc():
    async def _run():
        sources = [
            {
                "id": "2492",
                "citation_id": "2492",
                "page_number": [5, 6, 7],
                "start_line": 130,
                "end_line": 190,
                "content": (
                    "[ln:130] <!-- Page 5 -->\n"
                    "[ln:147] e) condeno a Empresa a pagar honorários advocatícios sucumbenciais conforme exposto na fundamentação."
                ),
                "validation_content": (
                    "[ln:80] <!-- Page 3 -->\n"
                    "[ln:81] ## HONORÁRIOS ADVOCATÍCIOS\n"
                    "[ln:82] Nos termos do art. 791-A da CLT, são devidos honorários advocatícios de sucumbência fixados entre 5% e 15%.\n"
                    "[ln:83] Considerando os parâmetros legais, condeno a Empresa a pagar honorários advocatícios sucumbenciais, fixados em 5% do valor que resultar da liquidação da sentença.\n"
                    "[ln:130] <!-- Page 5 -->\n"
                    "[ln:147] e) condeno a Empresa a pagar honorários advocatícios sucumbenciais conforme exposto na fundamentação."
                ),
            }
        ]

        response = (
            "- **Honorários Advocatícios Sucumbenciais** (5% sobre o valor da liquidação da sentença) "
            "[id_doc:2492|pag:1|ln:12-16]"
        )
        fixed, corrections, _ = await validate_and_fix_citations(response, sources)

        assert "[id_doc:2492|pag:3|ln:83]" in fixed
        assert any(c.get("status") == "line_reanchor" for c in corrections)

    asyncio.run(_run())

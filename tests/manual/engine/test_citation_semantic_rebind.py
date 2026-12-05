import asyncio

from pathyderm.generation.citation_validator import validate_and_fix_citations


def test_semantic_rebind_swaps_obviously_wrong_citation_to_better_source():
    async def _run():
        sources = [
            {
                "id": "5",
                "citation_id": "5",
                "page_number": 2,
                "start_line": 35,
                "end_line": 38,
                "content": "JOHN DOE\nJuiz do Trabalho Substituto\nassinatura do magistrado",
            },
            {
                "id": "17",
                "citation_id": "17",
                "page_number": 1,
                "start_line": 26,
                "end_line": 44,
                "content": (
                    "A solicitante foi admitida em 3 de março de 2021 para exercer a função "
                    "de Técnico de Enfermagem e continua laborando na Unidade Central - Serviço "
                    "de Enfermagem da UTI 3 Andar / Hospital Central."
                ),
            },
        ]

        response = (
            "- **Função:** Técnico de Enfermagem [id_doc:5|pag:2]\n"
            "- **Hospital:** Hospital Central [id_doc:5|pag:2]"
        )

        fixed, corrections, metrics = await validate_and_fix_citations(response, sources)

        assert "[id_doc:17|pag:1|ln:26-44]" in fixed
        assert "[id_doc:5|pag:2]" not in fixed
        assert any(c.get("status") == "semantic_rebind" for c in corrections)
        assert metrics["total_citations"] == 2

    asyncio.run(_run())


def test_semantic_rebind_prefers_admission_claim_source_over_table_row_date():
    async def _run():
        sources = [
            {
                "id": "19",
                "citation_id": "19",
                "page_number": 5,
                "start_line": 130,
                "end_line": 145,
                "content": (
                    "[ln:133] A Empresa impugna a alegação de labor contínuo em UTI desde a data da admissão.\n"
                    "[ln:142] 03/03/2021 165 ACMEHI 999 General\n"
                    "[ln:143] 01/11/2022 165 ACMEHI Serviço de Enfermagem da Uti 3"
                ),
            },
            {
                "id": "15",
                "citation_id": "15",
                "page_number": 1,
                "start_line": 26,
                "end_line": 44,
                "content": (
                    "[ln:29] A Solicitante narra que foi admitida pela Empresa em 3 de março de 2021, "
                    "para exercer a função de Técnico de Enfermagem e continua laborando na Unidade Central."
                ),
            },
        ]

        response = "- **Data de Admissão:** 3 de março de 2021 [id_doc:19|pag:5|ln:142]"
        fixed, corrections, _ = await validate_and_fix_citations(response, sources)

        assert "[id_doc:15|pag:1|ln:29]" in fixed
        assert "[id_doc:19|pag:5|ln:142]" not in fixed
        assert any(c.get("status") == "semantic_rebind" for c in corrections)

    asyncio.run(_run())


def test_line_reanchor_corrects_line_within_same_source_when_claim_matches_other_line():
    async def _run():
        sources = [
            {
                "id": "1",
                "citation_id": "1",
                "page_number": 1,
                "start_line": 6,
                "end_line": 18,
                "content": (
                    "[ln:7] ## DISPOSITIVO\n"
                    "[ln:9] Documento n°: 0000001-00.2025.0.00.0000\n"
                    "[ln:11] a) rejeito as preliminares arguidas."
                ),
            }
        ]

        response = "- **Documento:** 0000001-00.2025.0.00.0000 [id_doc:1|pag:1|ln:11]"
        fixed, corrections, _ = await validate_and_fix_citations(response, sources)

        assert "[id_doc:1|pag:1|ln:9]" in fixed or "[id_doc:1|pag:1|ln:9-9]" in fixed
        assert all("ln:11" not in part for part in [fixed])
        assert any(c.get("status") == "line_reanchor" for c in corrections)

    asyncio.run(_run())

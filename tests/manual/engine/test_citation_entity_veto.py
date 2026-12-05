import asyncio

from pathyderm.generation.citation_validator import validate_and_fix_citations


def test_semantic_rebind_entity_veto_blocks_rebind_when_source_has_exact_entity():
    async def _run():
        sources = [
            {
                "id": "5",
                "citation_id": "5",
                "page_number": 1,
                "start_line": 10,
                "end_line": 15,
                "content": (
                    "[ln:10] Prezado,\n"
                    "[ln:11] Seu agendamento de inspeção está confirmado.\n"
                    "[ln:12] testuser@example.com\n"
                ),
            },
            {
                "id": "18",
                "citation_id": "18",
                "page_number": 8,
                "start_line": 180,
                "end_line": 185,
                "content": (
                    "[ln:180] Considerando que as atividades da Solicitante eram\n"
                    "[ln:183] eminentemente administrativas, sem nenhum contato técnico/clínico\n"
                    "[ln:184] com pacientes.\n"
                ),
            },
        ]

        response = "- **Contato:** testuser@example.com [id_doc:5|pag:1|ln:12]"
        fixed, corrections, _ = await validate_and_fix_citations(response, sources)

        # Entity veto must block the rebind to source 18 because source 5 contains the exact email
        assert "[id_doc:5" in fixed
        assert "[id_doc:18" not in fixed
        assert not any(c.get("status") == "semantic_rebind" for c in corrections)

    asyncio.run(_run())

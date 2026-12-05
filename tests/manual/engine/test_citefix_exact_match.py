import asyncio

from pathyderm.generation.citation_validator import validate_and_fix_citations


def test_exact_match_enriches_bare_page_only_citation_with_line_info():
    async def _run():
        sources = [
            {
                "id": "10",
                "citation_id": "10",
                "page_number": 1,
                "start_line": 15,
                "end_line": 18,
                "content": (
                    "[ln:15] Outro texto.\n"
                    "[ln:16] The claimant Jane Example works as a Nursing Technician at Central Hospital, specifically in the Intensive Care Unit (ICU), 3rd Floor.\n"
                    "[ln:17] Conforme os autos do processo.\n"
                    "[ln:18] Mais texto."
                ),
            },
        ]

        response = (
            "The claimant Jane Example works as a Nursing Technician at Central Hospital, "
            "specifically in the Intensive Care Unit (ICU), 3rd Floor [id_doc:10|pag:1]."
        )

        fixed, corrections, metrics = await validate_and_fix_citations(response, sources)

        assert "[id_doc:10|pag:1|ln:" in fixed
        assert metrics["total_citations"] == 1
        assert metrics["removed_citations"] == 0
        assert not any(c.get("status") == "semantic_rebind" for c in corrections)

    asyncio.run(_run())

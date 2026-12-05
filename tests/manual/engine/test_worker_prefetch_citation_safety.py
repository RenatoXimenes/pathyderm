import asyncio

from pathyderm.agents.agent_tools import _tool_read_chunk_detail
from pathyderm.generation.citations.source_registry import SourceRegistry


class _DummyFullDocs:
    async def get_by_id(self, doc_id):
        if doc_id == "doc-abc":
            return {
                "content": "linha 1\nlinha 2\nlinha 3",
                "meta": {"filename": "arquivo.txt", "page_number": 5},
            }
        return None


class _DummyRag:
    def __init__(self):
        self.full_docs = _DummyFullDocs()


class _DummyMemory:
    def __init__(self):
        self.source_registry = SourceRegistry()
        self.scratchpad = {
            "retrieved_context_data": {},
            "valid_document_ids": [],
            "discovered_facts": [],
        }


def test_read_chunk_detail_can_resolve_context_id_without_registering_new_source():
    async def _run():
        memory = _DummyMemory()
        memory.source_registry.add(
            document_id="7",
            full_doc_id="doc-abc",
            filename="arquivo.txt",
            content_preview="prévia",
            score=1.0,
            page=5,
            start_line=130,
            end_line=153,
        )

        response = await _tool_read_chunk_detail(
            {"doc_id": "7", "_register_source": False, "limit_chars": 50},
            _DummyRag(),
            memory,
        )

        assert '<document id="doc-7">' in response
        assert "[ln:1] linha 1" in response
        assert len(memory.source_registry) == 1
        assert memory.scratchpad["retrieved_context_data"] == {}
        assert memory.scratchpad["valid_document_ids"] == []

    asyncio.run(_run())


def test_source_registry_upgrades_existing_record_with_more_precise_lines():
    registry = SourceRegistry()
    first = registry.add(
        document_id="17",
        full_doc_id="doc-abc",
        filename="arquivo.txt",
        content_preview="documento inteiro",
        score=0.3,
    )
    second = registry.add(
        document_id="17",
        full_doc_id="doc-abc",
        filename="arquivo.txt",
        content_preview="trecho preciso",
        score=0.9,
        page=5,
        start_line=130,
        end_line=153,
    )

    assert first is second
    assert second.page == 5
    assert second.start_line == 130
    assert second.end_line == 153
    assert second.score == 0.9


def test_source_registry_keeps_distinct_page_chunks_separate_for_same_document():
    registry = SourceRegistry()

    first = registry.add(
        document_id="2481",
        full_doc_id="doc-2481",
        filename="recurso.pdf",
        score=0.6,
        page=1,
        start_line=10,
        end_line=48,
    )
    second = registry.add(
        document_id="2481",
        full_doc_id="doc-2481",
        chunk_id="doc-2481::p8::c11",
        filename="recurso.pdf",
        score=0.0,
        page=8,
        start_line=180,
        end_line=210,
    )
    third = registry.add(
        document_id="2481",
        full_doc_id="doc-2481",
        chunk_id="doc-2481::p1::c0",
        filename="recurso.pdf",
        score=0.0,
        page=1,
        start_line=1,
        end_line=10,
    )

    assert first is not second
    assert third is first
    assert len(registry) == 2
    assert second.page == 8
    assert second.start_line == 180
    assert second.end_line == 210
    assert second.chunk_id == "doc-2481::p8::c11"
    assert third.page == 1
    assert third.start_line == 1
    assert third.end_line == 10
    assert third.chunk_id == "doc-2481::p1::c0"

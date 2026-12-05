import asyncio
import os
import sys
from unittest.mock import AsyncMock, MagicMock

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.base import BaseGraphStorage, BaseVectorStorage

from pathyderm.ingestion.extraction import extract_entities


async def mock_llm_func(prompt, **kwargs):
    # Return a mocked extraction result with correct delimiters and new fields
    return '("content_keywords"<|>"AI"<|>"Innovation")##("language"<|>"pt-BR")##("entity"<|>"Apple"<|>"ORG"<|>"Technology company"<|>0.99)##("relationship"<|>"Apple"<|>"iPhone"<|>"Produces"<|>"manufacturing"<|>1.0)'


async def test_metadata_propagation():
    print("Testing metadata propagation to entities and relationships...")

    # Mock components
    kg = MagicMock(spec=BaseGraphStorage)
    kg.has_node = AsyncMock(return_value=False)
    kg.get_node = AsyncMock(return_value=None)
    kg.upsert_node = AsyncMock()
    kg.has_edge = AsyncMock(return_value=False)
    kg.get_edge = AsyncMock(return_value=None)
    kg.upsert_edge = AsyncMock()

    entity_vdb = MagicMock(spec=BaseVectorStorage)
    entity_vdb.upsert = AsyncMock()

    rel_vdb = MagicMock(spec=BaseVectorStorage)
    rel_vdb.upsert = AsyncMock()

    # Mock config
    global_config = {
        "llm_model_func": mock_llm_func,
        "entity_extract_max_gleaning": 0,
        "addon_params": {},
        "llm_model_max_token_size": 1000,
        "tiktoken_model_name": "gpt-4o",
        "entity_summary_to_max_tokens": 500,
    }

    # Mock chunks with enriched metadata
    chunks = {
        "chunk1": {
            "content": "Apple produces iPhone.",
            "language": "en-US",
            "document_type": "news",
            "topics": ["tech", "business"],
            "entities": ["Apple", "iPhone"],
            "confidence": 0.95,
            "ingestion": {"model": "test"},
        }
    }

    # Run extraction
    await extract_entities(chunks, kg, entity_vdb, rel_vdb, global_config)

    # Verify entity_vdb upsert
    print("\nVerifying Entity VDB Upsert...")
    call_args = entity_vdb.upsert.call_args
    if call_args:
        data = call_args[0][0]
        # Check first entity
        key = next(iter(data.keys()))
        val = data[key]
        print(f"Entity Data: {val}")

        assert val["language"] == "pt-BR"  # Should be updated from extraction
        assert val["document_type"] == "news"
        assert "tech" in val["topics"]
        assert "AI" in val["topics"]  # Should be merged
        assert val["confidence"] == 0.99  # Should be from extraction
        assert val["chunk_type"] == "entity"
        assert "ingestion" in val
        print("Entity metadata check PASSED")
    else:
        print("Entity VDB upsert not called!")

    # Verify rel_vdb upsert
    print("\nVerifying Relationship VDB Upsert...")
    call_args = rel_vdb.upsert.call_args
    if call_args:
        data = call_args[0][0]
        # Check first rel
        key = next(iter(data.keys()))
        val = data[key]
        print(f"Relationship Data: {val}")

        assert val["language"] == "pt-BR"
        assert val["document_type"] == "news"
        assert "tech" in val["topics"]
        assert "AI" in val["topics"]
        assert val["chunk_type"] == "relationship"
        assert "ingestion" in val
        print("Relationship metadata check PASSED")
    else:
        print("Relationship VDB upsert not called!")


if __name__ == "__main__":
    asyncio.run(test_metadata_propagation())

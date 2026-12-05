import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import UserSettings
from pathyderm.pipelines.pathrag import PathRAG


class TestSettingsConfig(unittest.TestCase):
    def test_chunk_settings_propagation(self):
        print("\nTesting chunk settings propagation...")

        # Mock DB session
        mock_db = MagicMock()

        # Mock UserSettings
        mock_settings = UserSettings(
            user_id=1,
            chunk_token_size=500,
            chunk_overlap_token_size=50,
            provider="openai",
            embedding_provider="openai",
            openai_api_key="fixture-openai-key",
            model="gpt-4o",
            embedding_model="text-embedding-3-large",
        )

        mock_db.query.return_value.filter.return_value.first.return_value = mock_settings

        # Mock PathRAG init to avoid real initialization
        with patch("pathyderm.api.features.rag_manager.PathRAG") as MockPathRAG:
            # Call get_user_rag_instance
            get_user_rag_instance(mock_db, user_id=1)

            # Verify PathRAG was initialized with correct chunk sizes
            call_args = MockPathRAG.call_args
            kwargs = call_args[1]

            print(f"PathRAG init kwargs: {kwargs}")

            self.assertEqual(kwargs.get("chunk_token_size"), 500)
            self.assertEqual(kwargs.get("chunk_overlap_token_size"), 50)
            print("SUCCESS: Settings propagated to PathRAG init.")

    def test_chunking_with_custom_settings(self):
        print("\nTesting chunking with custom settings...")

        # Create a real PathRAG instance but mock internal storage/llm
        # We want to test the ainsert -> chunking flow

        # Mock dependencies
        mock_llm = MagicMock()
        mock_embedding = MagicMock()

        # Initialize PathRAG with small chunk size
        rag = PathRAG(
            working_dir="./test_data",
            llm_model_func=mock_llm,
            embedding_func=mock_embedding,
            chunk_token_size=10,  # Very small chunk size
            chunk_overlap_token_size=2,
        )

        # Mock storage to avoid actual DB ops
        rag.full_docs = MagicMock()

        # Make filter_keys return an awaitable
        async def mock_filter_keys(keys):
            return keys

        rag.full_docs.filter_keys = mock_filter_keys

        rag.full_docs.upsert = MagicMock()

        async def mock_upsert(docs):
            pass

        rag.full_docs.upsert = mock_upsert

        # Mock _insert_done to avoid further async complexity
        rag._insert_done = MagicMock()

        async def mock_insert_done():
            pass

        rag._insert_done = mock_insert_done

        # We need to mock chunking_by_token_size to verify it receives correct args
        with patch("pathyderm.pipelines.pathrag.chunking_by_token_size") as mock_chunking:
            mock_chunking.return_value = []  # Return empty to stop further processing

            import asyncio

            asyncio.run(rag.ainsert("some content", doc_metadata={"filename": "test.txt"}))

            # Verify chunking_by_token_size was called with correct args
            call_args = mock_chunking.call_args
            kwargs = call_args[1]

            print(f"chunking_by_token_size kwargs: {kwargs}")

            self.assertEqual(kwargs.get("max_token_size"), 10)
            self.assertEqual(kwargs.get("overlap_token_size"), 2)
            print("SUCCESS: PathRAG.ainsert uses configured chunk sizes.")


if __name__ == "__main__":
    unittest.main()

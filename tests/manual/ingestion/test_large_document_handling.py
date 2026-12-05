import logging
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.ingestion.chunking import chunking_by_token_size
from pathyderm.kg.postgres.kv import PostgresKVStorage

# Configure logging to see our added logs
logging.basicConfig(level=logging.INFO)


class TestLargeDocAndNul(unittest.TestCase):
    def test_chunking_large_doc(self):
        print("\nTesting chunking of large document...")

        # Create a large content string (approx 1.6M chars)
        # 1.6M chars is roughly 400k tokens
        large_content = "This is a test sentence. " * 64000
        print(f"Content length: {len(large_content)}")

        # Call chunking
        chunks = chunking_by_token_size(large_content, max_token_size=1200)

        print(f"Generated {len(chunks)} chunks.")

        # Verify no chunk is too big
        max_chunk_tokens = 0
        for i, chunk in enumerate(chunks):
            # We can't easily check token count without tiktoken, but we can check string length as proxy
            # 1200 tokens is roughly 4800 chars.
            # If we see 1.6M chars in one chunk, that's a fail.
            if len(chunk["content"]) > 20000:
                print(f"FAILURE: Chunk {i} is suspiciously large: {len(chunk['content'])} chars")
                self.fail(f"Chunk {i} is too large")

            max_chunk_tokens = max(max_chunk_tokens, chunk["tokens"])

        print(f"Max chunk tokens reported: {max_chunk_tokens}")
        self.assertLessEqual(max_chunk_tokens, 1200)
        print("SUCCESS: Chunking handled large document correctly.")

    def test_nul_sanitization_in_db(self):
        print("\nTesting NUL sanitization in DB layer...")

        # Mock session and execute
        mock_session = MagicMock()
        mock_session_cls = MagicMock(return_value=mock_session)
        mock_session.__enter__.return_value = mock_session

        # Initialize storage with mocked engine/session
        with (
            patch("pathyderm.kg.postgres.kv.get_engine"),
            patch("pathyderm.kg.postgres.kv.SessionLocal", mock_session_cls),
        ):
            mock_config = MagicMock()
            mock_embedding = MagicMock()
            storage = PostgresKVStorage(
                namespace="full_docs", global_config=mock_config, embedding_func=mock_embedding
            )

            # Data with NUL
            data = {
                "doc1": {
                    "content": "Content with \x00 NUL",
                    "document_id": "parent1",
                    "meta_key": "meta_val",
                }
            }

            # Run upsert (async)
            import asyncio

            asyncio.run(storage.upsert(data))

            # Verify execute was called
            args, _kwargs = mock_session.execute.call_args
            params = args[1]

            print(f"Params sent to DB: {params}")

            if "\x00" in params["content"]:
                print("FAILURE: NUL character passed to DB.")
                self.fail("NUL character not sanitized")
            else:
                print("SUCCESS: NUL character sanitized before DB.")
                self.assertEqual(params["content"], "Content with  NUL")


if __name__ == "__main__":
    unittest.main()

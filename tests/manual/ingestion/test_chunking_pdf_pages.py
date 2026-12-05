import unittest

from pathyderm.ingestion.chunking import chunking_by_token_size


class TestChunking(unittest.TestCase):
    def test_chunking_with_pages(self):
        # Create content with page markers
        # Page 1 has 100 tokens, Page 2 has 100 tokens.
        # Max token size 150.
        # Should create chunks that span pages.

        # We simulate tokens by using words (tiktoken approximates this)
        page1 = "word " * 100
        page2 = "word " * 100
        content = f"[Page 1]\n{page1}\n[Page 2]\n{page2}"

        results = chunking_by_token_size(content, max_token_size=150, overlap_token_size=0)

        # Expecting:
        # Chunk 1: ~150 tokens (Page 1 + part of Page 2) -> page_number should be [1, 2]
        # Chunk 2: ~50 tokens (rest of Page 2) -> page_number should be [2]

        print(f"Number of chunks: {len(results)}")
        for i, r in enumerate(results):
            print(f"Chunk {i}: tokens={r['tokens']}, pages={r['page_number']}")

        self.assertTrue(len(results) >= 2)
        self.assertIsInstance(results[0]["page_number"], list)

        # Verify first chunk spans pages (if logic works as expected)
        # Note: "word " is 1 token in gpt-4o usually.
        # 200 words total. 150 limit.
        # Chunk 1: 150 words. 100 from P1, 50 from P2. Pages [1, 2].
        # Chunk 2: 50 words. Pages [2].

        self.assertEqual(results[0]["page_number"], [1, 2])
        self.assertEqual(results[1]["page_number"], [2])

    def test_chunking_implicit_page1(self):
        content = "Start text\n[Page 2]\nNext text"
        results = chunking_by_token_size(content, max_token_size=1000)
        self.assertEqual(results[0]["page_number"], [1, 2])


if __name__ == "__main__":
    unittest.main()

import os
import sys
from unittest.mock import MagicMock

# Mock tqdm
mock_tqdm = MagicMock()
sys.modules["tqdm"] = mock_tqdm
sys.modules["tqdm.asyncio"] = mock_tqdm

# Add project root to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from pathyderm.ingestion.chunking import chunking_by_token_size


def test_chunking_with_pagemap():
    content = "Page 1 content here.\n\nPage 2 content here."
    # Map:
    # Page 1: "Page 1 content here." (0 to 20)
    # Page 2: "Page 2 content here." (22 to 42)
    # The "\n\n" (20-22) is technically between pages or part of one?
    # Let's say Page 1 ends at 20, Page 2 starts at 22.

    page_map = [(0, 20, 1), (22, 42, 2)]

    print(f"Testing content length: {len(content)}")
    print(f"Page map: {page_map}")

    chunks = chunking_by_token_size(content, max_token_size=10, page_map=page_map)

    print(f"\nGenerated {len(chunks)} chunks:")
    for i, chunk in enumerate(chunks):
        print(f"Chunk {i}:")
        print(f"  Content: {chunk['content']!r}")
        print(f"  Page Numbers: {chunk['page_number']}")
        print(f"  Char Index: {chunk['char_index']}")

        # Verification
        if i == 0:
            if 1 in chunk["page_number"] and 2 not in chunk["page_number"]:
                print("  [PASS] Chunk 1 correctly identified as Page 1")
            else:
                print("  [FAIL] Chunk 1 page identification incorrect")

        if "Page 2" in chunk["content"]:
            if 2 in chunk["page_number"]:
                print("  [PASS] Chunk with Page 2 content correctly identified")
            else:
                print("  [FAIL] Chunk with Page 2 content missing Page 2 number")


if __name__ == "__main__":
    test_chunking_with_pagemap()

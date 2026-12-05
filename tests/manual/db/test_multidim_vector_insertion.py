import asyncio
import os
import sys

import numpy as np
from dotenv import load_dotenv
from sqlalchemy import text

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.kg.postgres.vector import PostgresVectorDBStorage


# Mock embedding function
async def mock_embedding_func_768(texts):
    return [np.random.rand(768) for _ in texts]


async def mock_embedding_func_1536(texts):
    return [np.random.rand(1536) for _ in texts]


async def mock_embedding_func_3072(texts):
    return [np.random.rand(3072) for _ in texts]


async def run_test():
    load_dotenv()

    # Test 768 (Gemini)
    print("\n--- Testing 768 Dimensions (Gemini) ---")
    storage_768 = PostgresVectorDBStorage(
        global_config={},
        namespace="test_768",
        embedding_func=mock_embedding_func_768,
        meta_fields={"source"},
    )
    data_768 = {"doc1": {"content": "This is a gemini doc", "source": "gemini.txt"}}
    await storage_768.upsert(data_768)
    print("Upserted 768-dim vector.")

    results_768 = await storage_768.query("query", top_k=1)
    print(f"Query result: {len(results_768)} match")
    if results_768:
        print(f"Match ID: {results_768[0]['id']}")

    # Verify DB column usage
    with storage_768.Session() as session:
        row = session.execute(
            text(
                "SELECT embedding_768, embedding_1536, embedding_3072 FROM vector_store WHERE namespace='test_768'"
            )
        ).fetchone()
        if row:
            print(f"DB Check: embedding_768 is {'PRESENT' if row[0] is not None else 'NULL'}")
            print(f"DB Check: embedding_1536 is {'PRESENT' if row[1] is not None else 'NULL'}")
            print(f"DB Check: embedding_3072 is {'PRESENT' if row[2] is not None else 'NULL'}")

    # Test 1536 (Small)
    print("\n--- Testing 1536 Dimensions (Small) ---")
    storage_1536 = PostgresVectorDBStorage(
        global_config={},
        namespace="test_1536",
        embedding_func=mock_embedding_func_1536,
        meta_fields={"source"},
    )
    data_1536 = {"doc2": {"content": "This is a small doc", "source": "small.txt"}}
    await storage_1536.upsert(data_1536)
    print("Upserted 1536-dim vector.")

    results_1536 = await storage_1536.query("query", top_k=1)
    print(f"Query result: {len(results_1536)} match")

    # Verify DB column usage
    with storage_1536.Session() as session:
        row = session.execute(
            text(
                "SELECT embedding_768, embedding_1536, embedding_3072 FROM vector_store WHERE namespace='test_1536'"
            )
        ).fetchone()
        if row:
            print(f"DB Check: embedding_768 is {'PRESENT' if row[0] is not None else 'NULL'}")
            print(f"DB Check: embedding_1536 is {'PRESENT' if row[1] is not None else 'NULL'}")
            print(f"DB Check: embedding_3072 is {'PRESENT' if row[2] is not None else 'NULL'}")

    # Test 3072 (Large)
    print("\n--- Testing 3072 Dimensions (Large) ---")
    storage_3072 = PostgresVectorDBStorage(
        global_config={},
        namespace="test_3072",
        embedding_func=mock_embedding_func_3072,
        meta_fields={"source"},
    )
    data_3072 = {"doc3": {"content": "This is a large doc", "source": "large.txt"}}
    await storage_3072.upsert(data_3072)
    print("Upserted 3072-dim vector.")

    results_3072 = await storage_3072.query("query", top_k=1)
    print(f"Query result: {len(results_3072)} match")

    # Verify DB column usage
    with storage_3072.Session() as session:
        row = session.execute(
            text(
                "SELECT embedding_768, embedding_1536, embedding_3072 FROM vector_store WHERE namespace='test_3072'"
            )
        ).fetchone()
        if row:
            print(f"DB Check: embedding_768 is {'PRESENT' if row[0] is not None else 'NULL'}")
            print(f"DB Check: embedding_1536 is {'PRESENT' if row[1] is not None else 'NULL'}")
            print(f"DB Check: embedding_3072 is {'PRESENT' if row[2] is not None else 'NULL'}")

    # Clean up
    print("\nCleaning up test data...")
    with storage_3072.Session() as session:
        session.execute(
            text(
                "DELETE FROM vector_store WHERE namespace IN ('test_768', 'test_1536', 'test_3072')"
            )
        )
        session.commit()
    print("Cleanup complete.")


if __name__ == "__main__":
    asyncio.run(run_test())

import asyncio
import os
import sys

from dotenv import load_dotenv

# Add src to path
sys.path.append(os.path.join(os.path.dirname(__file__), "../src"))

from pathyderm.kg.postgres.vector import PostgresVectorDBStorage

load_dotenv(override=True)


async def test_vector_query_type():
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        print("Error: DATABASE_URL not found in .env")
        return

    # Initialize storage for NODES
    storage = PostgresVectorDBStorage(
        namespace="default",
        embedding_func=lambda x: [[0.1] * 1536 for _ in x],  # Mock embedding
        meta_fields={"entity_type"},
        global_config={},
        storage_type="nodes",
    )

    # Insert a dummy node if not exists (for testing)
    # We can just query existing nodes since we know there are some from previous steps

    print("Testing query_similar_with_filter with storage_type='nodes'...")

    # Mock embedding vector
    embedding = [0.1] * 1536

    try:
        results = await storage.query_similar_with_filter(
            embedding=embedding, filter_meta={}, top_k=1
        )

        print(f"Results: {results}")

        if not results:
            print(
                "No results found (might be expected if embeddings don't match well, but query executed)."
            )
        else:
            first_result = results[0]
            if "entity_name" in first_result:
                print("SUCCESS: Result contains 'entity_name'. It queried node_embeddings.")
            elif "id" in first_result and "chunk_index" in first_result.get("id", ""):
                print("FAILURE: Result looks like a chunk. It queried chunk_embeddings.")
            else:
                print(f"UNKNOWN: Result format: {first_result.keys()}")

    except Exception as e:
        print(f"ERROR: {e}")


if __name__ == "__main__":
    asyncio.run(test_vector_query_type())

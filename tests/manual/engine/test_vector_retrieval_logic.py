import asyncio

from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import SessionLocal


async def main():
    db = SessionLocal()

    # Let's bypass the API and just mock the embedding returned so we can test the vector search
    try:
        rag = get_user_rag_instance(db, user_id=1, namespace="1")
        print(
            f"RAG Initialized: Extractor={rag.llm_model_name}, Embedder={getattr(rag.embedding_func, 'model_name', 'unknown')}"
        )

        # Test vector search directly via DB query to see if the model_name filter works
        query = "quem é a empresa?"
        print(f"Querying: {query}")

        # Fetch actual DB row to get a valid embedding
        with rag.chunks_vdb.Session() as session:
            from sqlalchemy import text

            # Get any deepinfra Qwen embedding
            stmt = text(
                "SELECT embedding FROM chunk_embeddings WHERE namespace = '1' AND model_name = 'Qwen/Qwen3-Embedding-4B' LIMIT 1"
            )
            row = session.execute(stmt).first()

            if row:
                print("Found a Qwen embedding in the database to use as a mock query vector.")
                mock_vector = row[0]

                # Manually test the query with the exact model name Qwen/Qwen3-Embedding-4B
                # Just like PostgresVectorDBStorage.query does it
                stmt2 = text("""
                    SELECT ce.doc_id, ce.chunk_index, rd.content, ce.meta, 1 - (ce.embedding <=> :embedding) as score, ce.page_number, rd.parent_doc_id
                    FROM chunk_embeddings ce
                    JOIN rag_documents rd ON ce.chunk_id = rd.id AND ce.namespace = rd.namespace
                    WHERE ce.namespace = :namespace
                    AND ce.model_name = :model_name
                    ORDER BY ce.embedding <=> :embedding
                    LIMIT 5
                """)

                results = session.execute(
                    stmt2,
                    {
                        "namespace": "1",
                        "embedding": str(mock_vector),
                        "model_name": "Qwen/Qwen3-Embedding-4B",
                    },
                ).fetchall()
                print(f"Vector search returned {len(results)} chunks.")
                for r in results:
                    print(f"- Doc: {r.doc_id}, Score: {r.score:.4f}")

            else:
                print("No embeddings found for Qwen/Qwen3-Embedding-4B to mock the query.")

    except Exception as e:
        print(f"Error: {e}")
        import traceback

        traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())

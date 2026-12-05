import asyncio
import json
import os
import sys

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.pipelines.pathrag import PathRAG


# Mock Embedding and LLM to avoid API calls
class MockEmbedding:
    async def __call__(self, texts):
        import numpy as np

        return np.random.rand(len(texts), 1536)


async def mock_llm(*args, **kwargs):
    return "Mock response"


async def run_demo():
    load_dotenv()

    # Initialize PathRAG with mocks
    print("Initializing PathRAG...")
    rag = PathRAG(
        llm_model_func=mock_llm,
        embedding_func=MockEmbedding(),
        kv_storage="PostgresKVStorage",
        vector_storage="PostgresVectorDBStorage",
        graph_storage="PostgresGraphStorage",
    )

    # Clear previous test data
    print("Clearing 'chunks' namespace...")
    db_url = os.getenv("DATABASE_URL")
    engine = create_engine(db_url)
    with engine.connect() as conn:
        conn.execute(text("DELETE FROM vector_store WHERE namespace = 'chunks'"))
        conn.commit()

    # Sample Document
    filename = "contrato_frio.pdf"
    content = """
    [Page 1]
    CLÁUSULA PRIMEIRA - DO OBJETO
    1.1. O presente contrato tem como objeto a prestação de serviços em ambiente frio.
    
    [Page 2]
    CLÁUSULA SEGUNDA - DA INSALUBRIDADE
    2.1. Será pago adicional de insalubridade conforme NR-15.
    """

    print(f"Inserting document: {filename}...")
    await rag.ainsert(content, doc_metadata={"filename": filename})

    # Verify in Database
    print("\n--- Verifying Database Record ---")
    db_url = os.getenv("DATABASE_URL")
    engine = create_engine(db_url)

    with engine.connect() as conn:
        # Fetch one record
        stmt = text("SELECT * FROM vector_store WHERE namespace = 'chunks' LIMIT 1")
        row = conn.execute(stmt).mappings().first()

        if row:
            print("✅ Record Found!")
            print(f"Key: {row['key']}")
            print(f"Content (Column): {row['content'][:50]}...")
            print(f"Doc ID (Column): {row['doc_id']}")
            print(f"Source (Column): {row['source']}")
            print(f"Page Number (Column): {row['page_number']}")
            print(f"Chunk Index (Column): {row['chunk_index']}")
            print(f"Char Index (Column): {row['char_index']}")

            print("\n--- Meta JSONB (Enriched Fields) ---")
            meta = row["meta"]
            # Pretty print JSON
            print(json.dumps(meta, indent=2, ensure_ascii=False))

            # Check for deduplication
            if "content" not in meta and "filename" not in meta:
                print(
                    "\n✅ Deduplication successful: 'content' and promoted fields are NOT in JSONB."
                )
            else:
                print("\n❌ Deduplication failed: Promoted fields found in JSONB.")

        else:
            print("❌ No records found.")


if __name__ == "__main__":
    asyncio.run(run_demo())

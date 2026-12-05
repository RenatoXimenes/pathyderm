import asyncio

from sqlalchemy import text

from pathyderm.kg.postgres.graph import PostgresGraphStorage
from pathyderm.kg.postgres.kv import PostgresKVStorage


async def test_insert():
    kv = PostgresKVStorage(namespace="default", global_config={}, embedding_func=lambda x: [1.0])
    graph = PostgresGraphStorage(namespace="default", global_config={})

    # 1. Upsert into full_docs (rag_documents)
    print("Upserting rag_documents...")
    await kv.upsert(
        {
            "doc-9999": {
                "content": "Test content",
                "document_id": 9999,
                "filename": "test.txt",
            }
        }
    )

    # 2. Verify it exists
    with kv.Session() as s:
        res = s.execute(text("SELECT id FROM rag_documents WHERE id='doc-9999'")).fetchall()
        print("rag_documents query:", res)

    # 3. Try to upsert into graph_node_evidence
    print("Upserting graph node...")
    try:
        await graph.upsert_node(
            "TEST_NODE",
            {
                "entity_type": "UNKNOWN",
                "description": "Test",
                "source_id": "doc-9999::p1::c0",
                "chunk_ids": ["doc-9999::p1::c0"],
            },
        )
        print("Upserted graph node successfully!")
    except Exception as e:
        print("Graph node upsert failed:", e)


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    asyncio.run(test_insert())

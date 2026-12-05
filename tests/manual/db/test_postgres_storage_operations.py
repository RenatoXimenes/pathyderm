import asyncio
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.kg.postgres import PostgresGraphStorage, PostgresKVStorage, PostgresVectorDBStorage


# Mock embedding function
async def mock_embedding(texts):
    import numpy as np

    return np.random.rand(len(texts), 1536)


async def test_postgres_storage():
    print("Testing Postgres Storage...")

    # Config
    config = {"working_dir": "./data", "embedding_batch_num": 10}

    # 1. Test KV Storage
    print("\nTesting KV Storage...")
    kv = PostgresKVStorage(namespace="test_kv", global_config=config, embedding_func=None)
    await kv.drop()

    data = {"key1": {"value": "test1"}, "key2": {"value": "test2"}}
    await kv.upsert(data)

    retrieved = await kv.get_by_id("key1")
    print(f"Retrieved key1: {retrieved}")
    assert retrieved == {"value": "test1"}

    keys = await kv.all_keys()
    print(f"All keys: {keys}")
    assert "key1" in keys and "key2" in keys

    await kv.delete(["key1"])
    assert await kv.get_by_id("key1") is None
    print("KV Storage Test Passed!")

    # 2. Test Vector Storage
    print("\nTesting Vector Storage...")
    vec = PostgresVectorDBStorage(
        namespace="test_vec",
        global_config=config,
        embedding_func=mock_embedding,
        meta_fields={"source"},
    )

    vec_data = {
        "vec1": {"content": "hello world", "source": "doc1"},
        "vec2": {"content": "foo bar", "source": "doc2"},
    }
    await vec.upsert(vec_data)

    results = await vec.query("hello", top_k=1)
    print(f"Query result: {results}")
    assert len(results) == 1
    assert results[0]["id"] in ["vec1", "vec2"]
    print("Vector Storage Test Passed!")

    # 3. Test Graph Storage
    print("\nTesting Graph Storage...")
    graph = PostgresGraphStorage(namespace="test_graph", global_config=config, embedding_func=None)

    # Ensure we have a valid doc_id in rag_documents if there is a FK constraint.
    # Looking at the schema in postgres_impl.py:
    # GraphNode has FK to rag_documents.id
    # So we must insert a dummy document first.

    # However, the test might be running against a real DB or a fresh one.
    # If it's a real DB, we need to be careful.
    # The error message shows FK constraint violation? No, NotNullViolation.
    # But there IS a FK constraint in the schema:
    # ForeignKeyConstraint(['doc_id'], ['rag_documents.id'], ondelete='CASCADE')

    # So we need to insert a document into rag_documents first.
    # We can use the KV storage (full_docs) to do this.

    kv_docs = PostgresKVStorage(namespace="full_docs", global_config=config, embedding_func=None)
    await kv_docs.upsert({"doc1": {"content": "dummy content", "document_id": None}})

    await graph.upsert_node("node1", {"type": "test", "doc_id": "doc1"})
    await graph.upsert_node("node2", {"type": "test", "doc_id": "doc1"})
    await graph.upsert_edge("node1", "node2", {"weight": 1.0, "doc_id": "doc1"})

    assert await graph.has_node("node1")
    assert await graph.has_edge("node1", "node2")

    edge = await graph.get_edge("node1", "node2")
    print(f"Edge: {edge}")
    assert edge["weight"] == 1.0

    await graph.delete_node("node1")
    assert not await graph.has_node("node1")
    assert not await graph.has_edge("node1", "node2")

    # Test nodes() and edges() methods
    await graph.upsert_node("node3", {"type": "test", "doc_id": "doc1"})
    await graph.upsert_node("node4", {"type": "test", "doc_id": "doc1"})
    await graph.upsert_edge("node3", "node4", {"weight": 2.0, "doc_id": "doc1"})

    nodes = await graph.nodes()
    edges = await graph.edges()
    print(f"Nodes: {nodes}")
    print(f"Edges: {edges}")

    assert "node3" in nodes
    assert "node4" in nodes
    assert ("node3", "node4") in edges or ("node3", "node4") in [tuple(e) for e in edges]

    print("Graph Storage Test Passed!")


if __name__ == "__main__":
    asyncio.run(test_postgres_storage())

"""Exercise the migrated schema through all three KG stores."""

from uuid import uuid4

from sqlalchemy import inspect, text

from pathyderm.db.base import Base
from pathyderm.db.session import get_engine
from pathyderm.kg.postgres import PostgresGraphStorage, PostgresKVStorage, PostgresVectorDBStorage


def test_migrated_schema_matches_metadata():
    engine = get_engine()
    assert set(inspect(engine).get_table_names()) == {"alembic_version", *Base.metadata.tables}
    with engine.connect() as connection:
        extensions = set(connection.scalars(text("SELECT extname FROM pg_extension")))
        assert {"vector", "pg_trgm"} <= extensions
        indexes = set(connection.scalars(text("SELECT indexname FROM pg_indexes")))
        assert {
            "idx_rag_documents_fts",
            "idx_rag_documents_content_trgm",
            "idx_chunk_embeddings_hnsw_text_embedding_3_small",
            "idx_node_embeddings_hnsw_hv_qwen_qwen3_embedding_4b_1024d",
        } <= indexes


class ExampleEmbedding:
    model_name = "text-embedding-3-small"
    embedding_dim = 1536

    async def __call__(self, texts):
        return [[1.0] + [0.0] * (self.embedding_dim - 1) for _ in texts]


async def test_postgres_storage_round_trip():
    namespace = f"integration_{uuid4().hex}"
    config = {"embedding_batch_num": 10}
    embedding = ExampleEmbedding()
    kv = PostgresKVStorage(namespace, config, embedding, storage_mode="full_docs")
    graph = PostgresGraphStorage(namespace, config, embedding)
    vectors = PostgresVectorDBStorage(namespace, config, embedding, storage_type="chunks")

    try:
        await kv.upsert({"document": {"content": "Example building", "filename": "sample.txt"}})
        await kv.upsert({"chunk": {"content": "Example building"}})
        assert (await kv.get_by_id("document"))["content"] == "Example building"

        await graph.upsert_node("Building", {"doc_id": "document"})
        await graph.upsert_node("Project", {"doc_id": "document"})
        await graph.upsert_edge("Building", "Project", {"doc_id": "document", "weight": 1.0})
        assert (await graph.get_edge("Building", "Project"))["weight"] == 1.0

        await vectors.upsert(
            {
                "chunk": {
                    "content": "Example building",
                    "full_doc_id": "document",
                    "chunk_order_index": 0,
                }
            }
        )
        assert (await kv.full_text_search("building", top_k=1))[0]["chunk_id"] == "chunk"

        await kv.delete(["document"])
        assert await kv.full_text_search("building", top_k=1) == []
    finally:
        with get_engine().begin() as connection:
            for table in ("rag_documents", "graph_nodes"):
                connection.execute(
                    text(f"DELETE FROM {table} WHERE namespace = :namespace"),
                    {"namespace": namespace},
                )

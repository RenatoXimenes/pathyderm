from dotenv import load_dotenv

load_dotenv()

import asyncio

from pathyderm.kg.postgres.graph import PostgresGraphStorage
from pathyderm.kg.postgres.kv import PostgresKVStorage
from pathyderm.kg.postgres.vector import PostgresVectorDBStorage
from pathyderm.lib.base import QueryParam
from pathyderm.retrieval.global_search import _get_edge_data


async def test_search():
    print("Testing get_edge_data...")
    namespace = "test_namespace"
    global_config = {}

    kg = PostgresGraphStorage(namespace=namespace, global_config=global_config)
    vdb = PostgresVectorDBStorage(
        namespace=namespace, global_config=global_config, embedding_func=None
    )
    kv = PostgresKVStorage(namespace=namespace, global_config=global_config, embedding_func=None)

    # We don't have real embeddings set up here, so we'll mock the vector db search
    async def mock_query(*args, **kwargs):
        return [{"src_id": "test_src", "tgt_id": "test_tgt"}]

    vdb.query = mock_query

    # add fake node to db to test
    await kg.upsert_node("test_src", {"description": "test node"})
    await kg.upsert_node("test_tgt", {"description": "test node 2"})
    await kg.upsert_edge("test_src", "test_tgt", {"weight": 1.0, "description": "test edge"})

    try:
        res = await _get_edge_data(
            keywords="test",
            knowledge_graph_inst=kg,
            relationships_vdb=vdb,
            text_chunks_db=kv,
            query_param=QueryParam(max_token_for_global_context=1000, top_k=10),
            full_docs_db=None,
        )
        print("Success! Got result size:", len(res))

        # cleanup
        await kg.delete_node("test_src")
        await kg.delete_node("test_tgt")

    except Exception as e:
        print("Error details:", str(e))
        import traceback

        traceback.print_exc()


asyncio.run(test_search())

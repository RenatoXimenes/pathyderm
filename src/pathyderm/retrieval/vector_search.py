from pathyderm.lib.base import (
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
    TextChunkSchema,
)
from pathyderm.lib.utils import logger


async def _get_chunk_data(
    keywords,
    chunks_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
):
    results = await chunks_vdb.query(
        keywords, top_k=query_param.top_k, document_ids=query_param.document_ids
    )
    if not len(results):
        return []

    results = [r for r in results if r["score"] > query_param.min_score]

    # PostgresVectorDBStorage.query() already JOINs chunk_embeddings with
    # rag_documents and returns content directly. If results already have
    # content, skip the redundant KV lookup which uses mismatched IDs.
    if results and results[0].get("content"):
        logger.info(f"Chunk query found {len(results)} text units (direct from vector query)")
        return results

    # Fallback: Fetch full chunk data from KV storage using chunk_ids found in vector store
    data_tasks = [text_chunks_db.get_by_id(r["id"]) for r in results]

    import asyncio

    chunk_datas = await asyncio.gather(*data_tasks)

    # Filter out None results and combine with vector search metadata
    final_results = []
    for r, data in zip(results, chunk_datas, strict=False):
        if data:
            # Combine vector result fields with KV storage content
            combined = {**r, **data}
            final_results.append(combined)

    return final_results

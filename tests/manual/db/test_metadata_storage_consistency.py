import asyncio
import os
import sys

from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

# Add project root to sys.path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pathyderm.pipelines.pathrag import PathRAG

load_dotenv()

import numpy as np


async def mock_embedding_func(texts):
    return np.random.rand(len(texts), 1536)


async def mock_llm_func(prompt, **kwargs):
    return "Mock LLM response"


async def test_metadata_storage():
    # Initialize PathRAG with mock embedding and LLM
    rag = PathRAG(
        working_dir="./test_rag_metadata",
        kv_storage="PostgresKVStorage",
        vector_storage="PostgresVectorDBStorage",
        graph_storage="PostgresGraphStorage",
        embedding_func=mock_embedding_func,
        llm_model_func=mock_llm_func,
        chunk_token_size=20,  # Small chunk size for testing
        chunk_overlap_token_size=5,
    )

    # Clear existing chunks to avoid stale data
    db_url = os.getenv("DATABASE_URL")
    engine = create_engine(db_url)
    with engine.connect() as conn:
        conn.execute(text("DELETE FROM vector_store WHERE namespace = 'chunks'"))
        conn.commit()

    # Insert a dummy document
    doc_content = "This is a test document.\n[Page 1]\nIt has some content."
    doc_metadata = {"filename": "test_doc.pdf"}

    print("Inserting document...")
    await rag.ainsert(doc_content, doc_metadata=doc_metadata)

    # Verify metadata in Postgres
    db_url = os.getenv("DATABASE_URL")
    engine = create_engine(db_url)
    Session = sessionmaker(bind=engine)

    with Session() as session:
        # Check vector_store for chunks
        print("Checking vector_store...")
        result = session.execute(
            text("SELECT meta FROM vector_store WHERE namespace = 'chunks' LIMIT 1")
        ).first()

        if result:
            meta = result[0]
            print(f"Metadata found: {meta}")

            # Verify fields
            assert "full_doc_id" in meta, "full_doc_id missing"
            assert "chunk_order_index" in meta, "chunk_order_index missing"
            assert "content" in meta, "content missing"
            assert "filename" in meta, "filename missing"
            assert "page_number" in meta, "page_number missing"
            assert "char_index" in meta, "char_index missing"

            print(f"Page Number: {meta['page_number']}")
            print(f"Char Index: {meta['char_index']}")
            print(f"Filename: {meta['filename']}")

            assert meta["filename"] == "test_doc.pdf"
            assert meta["page_number"] == 1  # First page

            # Check content column
            result_content = session.execute(
                text(
                    "SELECT content, doc_id, source, page_number, chunk_index, char_index FROM vector_store WHERE namespace = 'chunks' LIMIT 1"
                )
            ).first()
            assert result_content is not None, "Content column query failed"
            assert result_content[0] == meta["content"], (
                "Content column does not match metadata content"
            )

            # Verify promoted columns
            print(f"DB doc_id: {result_content[1]}")
            print(f"DB source: {result_content[2]}")
            print(f"DB page_number: {result_content[3]}")

            assert result_content[1] == meta["full_doc_id"], "doc_id column mismatch"
            assert result_content[2] == meta["filename"], "source column mismatch"
            assert result_content[3] == meta["page_number"], "page_number column mismatch"
            assert result_content[4] == meta["chunk_order_index"], "chunk_index column mismatch"
            assert result_content[5] == meta["char_index"], "char_index column mismatch"

            print("Promoted columns verification PASSED!")

            # Verify content is NOT in meta JSONB (optimization check)
            result_meta = session.execute(
                text("SELECT meta FROM vector_store WHERE namespace = 'chunks' LIMIT 1")
            ).first()
            assert result_meta is not None
            meta_json = result_meta[0]
            # meta_json is already a dict because SQLAlchemy handles JSONB
            if isinstance(meta_json, str):
                import json

                meta_json = json.loads(meta_json)

            promoted_keys = [
                "content",
                "full_doc_id",
                "filename",
                "page_number",
                "chunk_order_index",
                "char_index",
            ]
            for k in promoted_keys:
                assert k not in meta_json, f"Key '{k}' SHOULD NOT be in meta JSONB (duplication)"
            print("Full deduplication check PASSED!")

            # Verify query returns content and promoted fields (it should be merged back)
            query_results = await rag.chunks_vdb.query("test query", top_k=1)
            assert len(query_results) > 0, "Query returned no results"

            res = query_results[0]
            assert "content" in res, "Query result missing content (merge failed)"
            assert res["content"] == meta["content"], "Query result content mismatch"

            assert "full_doc_id" in res, "Query result missing full_doc_id"
            assert res["full_doc_id"] == meta["full_doc_id"]

            assert "filename" in res, "Query result missing filename"
            assert res["filename"] == meta["filename"]

            assert "page_number" in res, "Query result missing page_number"
            assert res["page_number"] == meta["page_number"]

            print("Query re-injection verification PASSED!")

            # Verify Enriched Metadata Fields (should be in JSONB and Query result)
            enriched_keys = [
                "language",
                "document_type",
                "chunk_type",
                "topics",
                "entities",
                "evidence_type",
                "confidence",
                "ingestion",
            ]

            # Check JSONB first (they should be there)
            for k in enriched_keys:
                assert k in meta_json, f"Enriched key '{k}' missing from JSONB"

            # Check Query Result (they should be there)
            for k in enriched_keys:
                assert k in res, f"Enriched key '{k}' missing from Query result"

            assert res["language"] == "pt-BR"
            assert res["document_type"] == "pdf"  # Since filename is test_doc.pdf
            assert isinstance(res["ingestion"], dict)

            print("Enriched metadata verification PASSED!")

            print("Metadata verification PASSED!")
        else:
            print("No chunks found in vector_store!")


if __name__ == "__main__":
    asyncio.run(test_metadata_storage())

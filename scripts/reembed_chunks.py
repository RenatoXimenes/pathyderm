"""
Re-embed documents in a namespace that have KV content but no chunk embeddings.
This fixes the case where embeddings were deleted (e.g., wrong dimensions)
but the document content in rag_documents was preserved.

Usage:
    PYTHONPATH=src python3 scripts/reembed_chunks.py [--namespace default] [--dry-run]
"""

import argparse
import asyncio
import json
import os
import sys

from dotenv import load_dotenv

load_dotenv()

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


from pathyderm.api.features.rag_manager import get_user_rag_instance
from pathyderm.db.orm import SessionLocal


async def reembed_namespace(namespace: str, dry_run: bool = False, batch_size: int = 50):
    """Re-create embeddings for all chunks in a namespace."""
    from sqlalchemy import text

    db = SessionLocal()
    try:
        # Get the RAG instance for user 4 with the target namespace
        rag = get_user_rag_instance(db, user_id=4, namespace=namespace)

        # 1. Find chunks that need embedding (exist in rag_documents but not in chunk_embeddings)
        from sqlalchemy import create_engine

        engine = create_engine(os.getenv("DATABASE_URL"))

        with engine.connect() as conn:
            # Get chunk IDs (format: doc-hash::p1::c0)
            result = conn.execute(
                text("""
                SELECT rd.id, rd.content, rd.meta, rd.parent_doc_id
                FROM rag_documents rd
                WHERE rd.namespace = :namespace
                AND rd.id LIKE '%::%'
                AND NOT EXISTS (
                    SELECT 1 FROM chunk_embeddings ce
                    WHERE ce.chunk_id = rd.id AND ce.namespace = :namespace
                )
            """),
                {"namespace": namespace},
            )

            chunks_to_embed = []
            for row in result:
                chunks_to_embed.append(
                    {
                        "id": row[0],
                        "content": row[1],
                        "meta": row[2]
                        if isinstance(row[2], dict)
                        else (json.loads(row[2]) if row[2] else {}),
                        "parent_doc_id": row[3],
                    }
                )

        print(
            f"\nFound {len(chunks_to_embed)} chunks needing embeddings in namespace '{namespace}'"
        )

        if dry_run:
            print("DRY RUN - would embed these chunks:")
            for c in chunks_to_embed[:10]:
                print(f"  {c['id']} ({len(c['content'])} chars)")
            if len(chunks_to_embed) > 10:
                print(f"  ... and {len(chunks_to_embed) - 10} more")
            return

        if not chunks_to_embed:
            print("Nothing to do!")
            return

        # 2. Embed in batches
        total = len(chunks_to_embed)
        for i in range(0, total, batch_size):
            batch = chunks_to_embed[i : i + batch_size]
            print(
                f"\nEmbedding batch {i // batch_size + 1}/{(total + batch_size - 1) // batch_size} ({len(batch)} chunks)..."
            )

            # Build the data dict that chunks_vdb.upsert expects
            data = {}
            for chunk in batch:
                # Parse the chunk ID to get doc_id and chunk_index
                # Format: doc-hash::p1::c0
                parts = chunk["id"].split("::")
                if len(parts) >= 3:
                    doc_id = parts[0]
                    page_str = parts[1]  # e.g., "p1"
                    chunk_str = parts[2]  # e.g., "c0"

                    page_number = int(page_str.replace("p", ""))
                    chunk_index = int(chunk_str.replace("c", ""))
                else:
                    doc_id = chunk["id"]
                    page_number = 1
                    chunk_index = 0

                meta = chunk["meta"] or {}

                data[chunk["id"]] = {
                    "content": chunk["content"],
                    "full_doc_id": doc_id,
                    "doc_id": doc_id,
                    "chunk_order_index": chunk_index,
                    "page_number": page_number,
                    "source_chunk_id": chunk["id"],
                    **{
                        k: v
                        for k, v in meta.items()
                        if k
                        in {
                            "filename",
                            "language",
                            "document_type",
                            "chunk_type",
                            "topics",
                            "entities",
                            "evidence_type",
                            "confidence",
                            "ingestion",
                            "start_line",
                            "end_line",
                        }
                    },
                }

            # Upsert to vector store
            await rag.chunks_vdb.upsert(data)
            print(f"  ✓ Embedded {len(batch)} chunks")

        print(f"\n✅ Done! Re-embedded {total} chunks in namespace '{namespace}'")

        # Verify
        with engine.connect() as conn:
            result = conn.execute(
                text("SELECT count(*) FROM chunk_embeddings WHERE namespace = :namespace"),
                {"namespace": namespace},
            )
            count = result.scalar()
            print(f"Total chunk_embeddings in '{namespace}': {count}")

    finally:
        db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Re-embed chunks missing from chunk_embeddings")
    parser.add_argument(
        "--namespace", default="default", help="Namespace to re-embed (default: 'default')"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Show what would be done without doing it"
    )
    parser.add_argument(
        "--batch-size", type=int, default=50, help="Batch size for embedding (default: 50)"
    )
    args = parser.parse_args()

    asyncio.run(reembed_namespace(args.namespace, args.dry_run, args.batch_size))

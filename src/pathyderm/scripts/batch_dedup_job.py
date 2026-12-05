from dotenv import load_dotenv

load_dotenv()

import argparse
import asyncio
import logging
import os
import time

from sqlalchemy import create_engine, text

logging.basicConfig(level=logging.INFO, format="%(message)s")

import logging

from pathyderm.kg.resolution.deduplicator import evaluate_pair
from pathyderm.kg.resolution.merge_ops import apply_merges

logger = logging.getLogger(__name__)


class DummyGraphStorage:
    def __init__(self, dsn, namespace):
        self.engine = create_engine(dsn)
        self.namespace = namespace


class DummyPipeline:
    def __init__(self, dsn, namespace):
        self.graph_storage = DummyGraphStorage(dsn, namespace)


async def run_batch_dedup(
    dsn: str, namespace: str, dry_run: bool = True, sim_threshold: float = 0.85
):
    """
    Find clusters of similar entities in the graph (via vector similarity) inside a namespace.
    Evaluate them using deduplicator logic, and apply merges.
    """
    pipeline = DummyPipeline(dsn, namespace)
    engine = pipeline.graph_storage.engine

    # 1. Fetch all nodes and embeddings in namespace
    logger.info(f"Querying vector database for namespace: {namespace}")
    with engine.connect() as conn:
        # Instead of cross join which is O(N^2) in postgres, we do a python-side loop or bounded cursor.
        # But for script simplicity, fetch all embeddings into memory if not huge.
        result = conn.execute(
            text("""
                SELECT n.node_id, n.data->>'description' as desc
                FROM graph_nodes n
                WHERE n.namespace = :ns
            """),
            {"ns": namespace},
        )
        nodes = [(row[0], row[1] or "") for row in result.fetchall()]

    logger.info(f"Loaded {len(nodes)} nodes from {namespace}.")
    if not nodes:
        return

    # We will compute similarities using pgvector directly to avoid loading vectors
    # pgvector `1 - (e1 <=> e2)` gives cosine similarity
    logger.info("Finding candidates via pgvector (Cosine > :thresh) ...")
    t0 = time.time()

    candidates_query = """
        SELECT 
            n1.node_id AS id1, 
            n2.node_id AS id2,
            n1.data->>'description' as desc1,
            n2.data->>'description' as desc2,
            1 - (e1.embedding <=> e2.embedding) AS sim
        FROM node_embeddings e1
        JOIN node_embeddings e2 ON e1.namespace = e2.namespace AND e1.node_id > e2.node_id
        JOIN graph_nodes n1 ON n1.namespace = e1.namespace AND n1.node_id = e1.node_id
        JOIN graph_nodes n2 ON n2.namespace = e2.namespace AND n2.node_id = e2.node_id
        WHERE e1.namespace = :ns 
        AND 1 - (e1.embedding <=> e2.embedding) > :thresh
    """

    candidates = []
    with engine.connect() as conn:
        res = conn.execute(text(candidates_query), {"ns": namespace, "thresh": sim_threshold})
        for row in res.fetchall():
            candidates.append(
                {
                    "id1": row[0],
                    "id2": row[1],
                    "desc1": row[2] or "",
                    "desc2": row[3] or "",
                    "sim": float(row[4]),
                }
            )

    logger.info(f"Found {len(candidates)} candidate pairs in {time.time() - t0:.2f}s")

    merges_to_apply = []
    processed_nodes = set()

    for cand in candidates:
        id1 = cand["id1"]
        id2 = cand["id2"]

        # Avoid merging a node that has already been merged into something else in this pass
        if id1 in processed_nodes or id2 in processed_nodes:
            continue

        desc1 = cand["desc1"]
        desc2 = cand["desc2"]

        # Evaluate using our multi-stage deductive logic
        # Without LLM for now, just deterministic + Jaccard
        should_merge = await evaluate_pair(id1, id2, desc1, desc2)

        if should_merge:
            logger.info(f"MATCH FOUND: '{id1}' == '{id2}' (Similarity: {cand['sim']:.3f})")
            # Decide who is target (keep) and who is source (drop)
            # A good heuristic is to keep the longer name, or the one that is NOT an acronym
            if len(id1) > len(id2):
                target, source = id1, id2
            else:
                target, source = id2, id1

            merges_to_apply.append({"source": source, "target": target})
            processed_nodes.add(source)
            # target can still be merged into another target, but simpler if we mark it processed too to avoid chains
            processed_nodes.add(target)

    logger.info(f"Total verified merges to execute: {len(merges_to_apply)}")

    if dry_run:
        logger.info("DRY-RUN enabled. No database modifications were made.")
        for idx, m in enumerate(merges_to_apply):
            logger.info(f"[{idx + 1}] Will merge: '{m['source']}' -> '{m['target']}'")
    else:
        if merges_to_apply:
            logger.info("EXECUTE enabled. Applying merges in transaction...")
            count = await apply_merges(pipeline, merges_to_apply)
            logger.info(f"Applied {count} merges.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="PathRAG Offline Entity Deduplicator")
    parser.add_argument(
        "--ns", type=str, required=True, help="Namespace to deduplicate (e.g., user_4_root)"
    )
    parser.add_argument(
        "--dsn", type=str, default=os.environ["DATABASE_URL"], help="Postgres DB DSN"
    )
    parser.add_argument(
        "--execute", action="store_true", help="Apply the merges. If omitted, runs in dry-run mode."
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=0.85,
        help="Vector cosine similarity threshold to consider pre-candidates.",
    )

    args = parser.parse_args()

    asyncio.run(
        run_batch_dedup(
            dsn=args.dsn, namespace=args.ns, dry_run=not args.execute, sim_threshold=args.threshold
        )
    )

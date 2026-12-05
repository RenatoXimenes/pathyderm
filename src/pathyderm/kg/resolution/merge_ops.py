from sqlalchemy import text

from pathyderm.lib.utils import logger


async def apply_merges(pipeline, merges):
    """
    Executes a list of merges in a single transaction.
    merges: [{"source": id, "target": id}, ...]
    """
    import time

    t_start = time.monotonic()
    count = 0

    if not merges:
        return 0

    if not hasattr(pipeline.graph_storage, "engine"):
        logger.warning("Graph storage has no engine; merge skipped.")
        return 0

    namespace = getattr(pipeline.graph_storage, "namespace", None)
    ns_filter = "AND namespace = :namespace" if namespace else ""
    gee2_ns_filter = "AND gee2.namespace = :namespace" if namespace else ""
    ns_params = {"namespace": namespace} if namespace else {}

    with pipeline.graph_storage.engine.connect() as conn:
        for merge in merges:
            keep_id = merge["target"].strip('"')
            drop_id = merge["source"].strip('"')
            params = {"keep": keep_id, "drop": drop_id, **ns_params}

            _execute_single_merge(conn, keep_id, drop_id, ns_filter, gee2_ns_filter, params)
            count += 1

        conn.commit()

    elapsed = time.monotonic() - t_start
    logger.info(f"Applied {count} merges in single transaction ({elapsed:.1f}s)")

    logger.info("Reloading in-memory graph from database...")
    if hasattr(pipeline.graph_storage, "_load_graph"):
        pipeline.graph_storage._load_graph()
    return count


def _execute_single_merge(conn, keep_id, drop_id, ns_filter, gee2_ns_filter, params):
    """Execute all SQL statements for merging drop_id into keep_id (no commit)."""

    # 1. Ensure keep node exists
    conn.execute(
        text(
            f"""
            INSERT INTO graph_nodes (namespace, node_id, data)
            SELECT namespace, :keep, data
            FROM graph_nodes
            WHERE node_id = :drop {ns_filter}
            ON CONFLICT (namespace, node_id) DO NOTHING
        """
        ),
        params,
    )

    # 2. Transfer unique node evidence
    conn.execute(
        text(
            f"""
            UPDATE graph_node_evidence
            SET node_id = :keep
            WHERE node_id = :drop {ns_filter}
            AND doc_id NOT IN (
                SELECT doc_id FROM graph_node_evidence
                WHERE node_id = :keep {ns_filter}
            )
        """
        ),
        params,
    )

    # 3. Merge chunk_ids for overlapping node evidence
    conn.execute(
        text(
            f"""
            WITH to_merge AS (
                SELECT doc_id, chunk_ids
                FROM graph_node_evidence
                WHERE node_id = :drop {ns_filter}
            )
            UPDATE graph_node_evidence
            SET chunk_ids = ARRAY(
                SELECT DISTINCT unnest(graph_node_evidence.chunk_ids || to_merge.chunk_ids)
            )
            FROM to_merge
            WHERE graph_node_evidence.node_id = :keep
            AND graph_node_evidence.doc_id = to_merge.doc_id
            {ns_filter}
        """
        ),
        params,
    )

    # 4. Delete remaining drop node evidence
    conn.execute(
        text(f"DELETE FROM graph_node_evidence WHERE node_id = :drop {ns_filter}"),
        params,
    )

    # 5. Transfer outgoing edges (source = drop -> source = keep)
    conn.execute(
        text(
            f"""
            INSERT INTO graph_edges (namespace, source_id, target_id, relation_type, data)
            SELECT namespace, :keep, target_id, relation_type, data
            FROM graph_edges
            WHERE source_id = :drop {ns_filter}
            ON CONFLICT (namespace, source_id, target_id, relation_type) DO NOTHING
        """
        ),
        params,
    )

    # 6. Merge outgoing edge evidence chunk_ids
    conn.execute(
        text(
            f"""
            WITH to_merge AS (
                SELECT source_id, target_id, relation_type, doc_id, chunk_ids
                FROM graph_edge_evidence
                WHERE source_id = :drop {ns_filter}
            )
            UPDATE graph_edge_evidence
            SET chunk_ids = ARRAY(
                SELECT DISTINCT unnest(graph_edge_evidence.chunk_ids || to_merge.chunk_ids)
            )
            FROM to_merge
            WHERE graph_edge_evidence.source_id = :keep
            AND graph_edge_evidence.target_id = to_merge.target_id
            AND graph_edge_evidence.relation_type = to_merge.relation_type
            AND graph_edge_evidence.doc_id = to_merge.doc_id
            {ns_filter}
        """
        ),
        params,
    )

    # 7. Transfer unique outgoing edge evidence
    conn.execute(
        text(
            f"""
            UPDATE graph_edge_evidence
            SET source_id = :keep
            WHERE source_id = :drop {ns_filter}
            AND NOT EXISTS (
                SELECT 1 FROM graph_edge_evidence AS gee2
                WHERE gee2.source_id = :keep
                AND gee2.target_id = graph_edge_evidence.target_id
                AND gee2.relation_type = graph_edge_evidence.relation_type
                AND gee2.doc_id = graph_edge_evidence.doc_id
                {gee2_ns_filter}
            )
        """
        ),
        params,
    )

    # 8. Delete remaining outgoing edge evidence and edges for drop
    conn.execute(
        text(f"DELETE FROM graph_edge_evidence WHERE source_id = :drop {ns_filter}"),
        params,
    )
    conn.execute(
        text(f"DELETE FROM graph_edges WHERE source_id = :drop {ns_filter}"),
        params,
    )

    # 9. Transfer incoming edges (target = drop -> target = keep)
    conn.execute(
        text(
            f"""
            INSERT INTO graph_edges (namespace, source_id, target_id, relation_type, data)
            SELECT namespace, source_id, :keep, relation_type, data
            FROM graph_edges
            WHERE target_id = :drop {ns_filter}
            ON CONFLICT (namespace, source_id, target_id, relation_type) DO NOTHING
        """
        ),
        params,
    )

    # 10. Merge incoming edge evidence chunk_ids
    conn.execute(
        text(
            f"""
            WITH to_merge AS (
                SELECT source_id, target_id, relation_type, doc_id, chunk_ids
                FROM graph_edge_evidence
                WHERE target_id = :drop {ns_filter}
            )
            UPDATE graph_edge_evidence
            SET chunk_ids = ARRAY(
                SELECT DISTINCT unnest(graph_edge_evidence.chunk_ids || to_merge.chunk_ids)
            )
            FROM to_merge
            WHERE graph_edge_evidence.target_id = :keep
            AND graph_edge_evidence.source_id = to_merge.source_id
            AND graph_edge_evidence.relation_type = to_merge.relation_type
            AND graph_edge_evidence.doc_id = to_merge.doc_id
            {ns_filter}
        """
        ),
        params,
    )

    # 11. Transfer unique incoming edge evidence
    conn.execute(
        text(
            f"""
            UPDATE graph_edge_evidence
            SET target_id = :keep
            WHERE target_id = :drop {ns_filter}
            AND NOT EXISTS (
                SELECT 1 FROM graph_edge_evidence AS gee2
                WHERE gee2.target_id = :keep
                AND gee2.source_id = graph_edge_evidence.source_id
                AND gee2.relation_type = graph_edge_evidence.relation_type
                AND gee2.doc_id = graph_edge_evidence.doc_id
                {gee2_ns_filter}
            )
        """
        ),
        params,
    )

    # 12. Delete remaining incoming edge evidence and edges for drop
    conn.execute(
        text(f"DELETE FROM graph_edge_evidence WHERE target_id = :drop {ns_filter}"),
        params,
    )
    conn.execute(
        text(f"DELETE FROM graph_edges WHERE target_id = :drop {ns_filter}"),
        params,
    )

    # 13. Delete the drop node
    conn.execute(
        text(f"DELETE FROM graph_nodes WHERE node_id = :drop {ns_filter}"),
        params,
    )


async def merge_nodes(pipeline, keep_id, drop_id):
    """
    Merges drop_id into keep_id (single merge, own transaction).
    """
    keep_id = keep_id.strip('"')
    drop_id = drop_id.strip('"')
    logger.info(f"Merging {drop_id} -> {keep_id}")

    if not hasattr(pipeline.graph_storage, "engine"):
        logger.warning("Graph storage has no engine; merge skipped.")
        return

    namespace = getattr(pipeline.graph_storage, "namespace", None)
    ns_filter = "AND namespace = :namespace" if namespace else ""
    gee2_ns_filter = "AND gee2.namespace = :namespace" if namespace else ""
    ns_params = {"namespace": namespace} if namespace else {}
    params = {"keep": keep_id, "drop": drop_id, **ns_params}

    with pipeline.graph_storage.engine.connect() as conn:
        _execute_single_merge(conn, keep_id, drop_id, ns_filter, gee2_ns_filter, params)
        conn.commit()

    logger.info(f"Vector for {drop_id} will be automatically deleted via DB CASCADE.")

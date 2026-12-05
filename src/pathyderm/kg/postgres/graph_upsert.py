import json

import networkx as nx
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from pathyderm.lib.utils import logger

from .utils import _chunk_ids_from_data, _doc_id_from_chunk_id


def _group_chunk_ids_by_doc(chunk_ids: list[str]) -> dict[str, list[str]]:
    doc_to_chunks: dict[str, list[str]] = {}
    for chunk_id in chunk_ids:
        doc_id = _doc_id_from_chunk_id(chunk_id)
        if not doc_id:
            continue
        doc_to_chunks.setdefault(doc_id, []).append(chunk_id)
    return doc_to_chunks


def _upsert_node_with_evidence(session, namespace: str, node_id: str, data: dict):
    stmt_node = text(
        """
        INSERT INTO graph_nodes (namespace, node_id, data)
        VALUES (:namespace, :node_id, :data)
        ON CONFLICT (namespace, node_id) DO UPDATE SET
        data = graph_nodes.data || :data
    """
    )
    session.execute(
        stmt_node,
        {
            "namespace": namespace,
            "node_id": node_id,
            "data": json.dumps(data),
        },
    )

    chunk_ids = _chunk_ids_from_data(data)
    if chunk_ids:
        doc_to_chunks = _group_chunk_ids_by_doc(chunk_ids)
        for doc_id, doc_chunks in doc_to_chunks.items():
            _upsert_node_evidence(
                session=session,
                namespace=namespace,
                node_id=node_id,
                doc_id=doc_id,
                chunk_ids=doc_chunks,
                data=data,
            )
        return

    doc_id = data.get("doc_id") or data.get("source_id")
    if doc_id:
        _upsert_node_evidence(
            session=session,
            namespace=namespace,
            node_id=node_id,
            doc_id=doc_id,
            chunk_ids=data.get("chunk_ids", []),
            data=data,
        )


def _upsert_node_evidence(
    session,
    namespace: str,
    node_id: str,
    doc_id: str,
    chunk_ids: list[str],
    data: dict,
):
    stmt_evidence = text(
        """
        INSERT INTO graph_node_evidence (namespace, node_id, doc_id, chunk_ids, data)
        VALUES (:namespace, :node_id, :doc_id, :chunk_ids, :data)
        ON CONFLICT (namespace, node_id, doc_id) DO UPDATE SET
        data = graph_node_evidence.data || :data,
        chunk_ids = (
            SELECT array_agg(DISTINCT x)
            FROM unnest(COALESCE(graph_node_evidence.chunk_ids, '{}') || :chunk_ids) t(x)
        )
    """
    )
    try:
        session.execute(
            stmt_evidence,
            {
                "namespace": namespace,
                "node_id": node_id,
                "doc_id": doc_id,
                "chunk_ids": chunk_ids,
                "data": json.dumps(data),
            },
        )
    except IntegrityError as e:
        # If ForeignKeyViolation occurs, it means the document was deleted concurrently.
        # We gracefully rollback the session for this statement and ignore to prevent pipeline crash.
        logger.warning(
            f"Failed to insert graph node evidence for doc_id {doc_id} (node: {node_id}). Ignoring... Details: {e}"
        )
        session.rollback()


def _upsert_edge_with_evidence(
    session,
    namespace: str,
    source_node_id: str,
    target_node_id: str,
    data: dict,
):
    relation_type = data.get("label") or data.get("type") or "related"

    stmt_edge = text(
        """
        INSERT INTO graph_edges (namespace, source_id, target_id, relation_type, data)
        VALUES (:namespace, :source, :target, :relation_type, :data)
        ON CONFLICT (namespace, source_id, target_id, relation_type) DO UPDATE SET
        data = graph_edges.data || :data
    """
    )
    session.execute(
        stmt_edge,
        {
            "namespace": namespace,
            "source": source_node_id,
            "target": target_node_id,
            "relation_type": relation_type,
            "data": json.dumps(data),
        },
    )

    chunk_ids = _chunk_ids_from_data(data)
    if chunk_ids:
        doc_to_chunks = _group_chunk_ids_by_doc(chunk_ids)
        for doc_id, doc_chunks in doc_to_chunks.items():
            _upsert_edge_evidence(
                session=session,
                namespace=namespace,
                source_node_id=source_node_id,
                target_node_id=target_node_id,
                relation_type=relation_type,
                doc_id=doc_id,
                chunk_ids=doc_chunks,
                data=data,
            )
        return

    doc_id = data.get("doc_id") or data.get("source_id")
    if doc_id:
        _upsert_edge_evidence(
            session=session,
            namespace=namespace,
            source_node_id=source_node_id,
            target_node_id=target_node_id,
            relation_type=relation_type,
            doc_id=doc_id,
            chunk_ids=data.get("chunk_ids", []),
            data=data,
        )


def _upsert_edge_evidence(
    session,
    namespace: str,
    source_node_id: str,
    target_node_id: str,
    relation_type: str,
    doc_id: str,
    chunk_ids: list[str],
    data: dict,
):
    stmt_edge_evidence = text(
        """
        INSERT INTO graph_edge_evidence (namespace, source_id, target_id, relation_type, doc_id, chunk_ids, data)
        VALUES (:namespace, :source, :target, :relation_type, :doc_id, :chunk_ids, :data)
        ON CONFLICT (namespace, source_id, target_id, relation_type, doc_id) DO UPDATE SET
        data = graph_edge_evidence.data || :data,
        chunk_ids = (
            SELECT array_agg(DISTINCT x)
            FROM unnest(COALESCE(graph_edge_evidence.chunk_ids, '{}') || :chunk_ids) t(x)
        )
    """
    )
    try:
        session.execute(
            stmt_edge_evidence,
            {
                "namespace": namespace,
                "source": source_node_id,
                "target": target_node_id,
                "relation_type": relation_type,
                "doc_id": doc_id,
                "chunk_ids": chunk_ids,
                "data": json.dumps(data),
            },
        )
    except IntegrityError as e:
        logger.warning(
            f"Failed to insert graph edge evidence for doc_id {doc_id} (edge: {source_node_id} -> {target_node_id}). Ignoring... Details: {e}"
        )
        session.rollback()


def upsert_graph(session, namespace: str, graph: nx.Graph):
    for node_id, data in graph.nodes(data=True):
        _upsert_node_with_evidence(session, namespace, node_id, data)

    for source, target, data in graph.edges(data=True):
        _upsert_edge_with_evidence(session, namespace, source, target, data)

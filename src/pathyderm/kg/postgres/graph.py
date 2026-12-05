from dataclasses import dataclass

import networkx as nx
from sqlalchemy import delete, select, text

from pathyderm.db.session import SessionLocal, get_engine
from pathyderm.lib.base import BaseGraphStorage
from pathyderm.lib.utils import logger

from .graph_upsert import (
    _upsert_edge_with_evidence,
    _upsert_node_with_evidence,
    upsert_graph,
)
from .models import (
    GraphEdge,
    GraphNode,
)
from .utils import (
    run_in_executor,
)

# Module-level NetworkX graph cache: shared across all PostgresGraphStorage instances
# Keyed by namespace string → nx.Graph
_networkx_graph_cache: dict[str, nx.Graph] = {}


@dataclass
class PostgresGraphStorage(BaseGraphStorage):
    def __post_init__(self):
        self.engine = get_engine()
        self.Session = SessionLocal

    def invalidate_graph_cache(self):
        """Invalidate the cached NetworkX graph for this namespace."""
        ns = self.namespace
        if ns in _networkx_graph_cache:
            del _networkx_graph_cache[ns]
            logger.info(f"NetworkX graph cache invalidated for namespace: {ns}")

    async def get_networkx_graph(self) -> nx.Graph:
        """Return a cached NetworkX graph, rebuilding from DB only if needed.

        Edges load attrs (description/keywords/relation_type) extracted from
        JSONB `data`. PathRAG uses this for semantic prancing of neighbors in
        hub nodes (cross-encoder needs the edge text to rank).
        When two edges share the pair (u,v) in different relation_types,
        nx.Graph collapses to one — we preserve the last deals with all
        keywords/descriptions concatenated not to lose signal.
        """
        ns = self.namespace
        if ns in _networkx_graph_cache:
            return _networkx_graph_cache[ns]

        G = nx.Graph()

        # Loads date edges (JSONB) into a single query to avoid N+1.
        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_prefix = self.namespace[:-1] + "%"
                rows = session.execute(
                    select(
                        GraphEdge.source_id,
                        GraphEdge.target_id,
                        GraphEdge.relation_type,
                        GraphEdge.data,
                    ).where(GraphEdge.namespace.like(ns_prefix))
                ).fetchall()
            else:
                rows = session.execute(
                    select(
                        GraphEdge.source_id,
                        GraphEdge.target_id,
                        GraphEdge.relation_type,
                        GraphEdge.data,
                    ).where(GraphEdge.namespace == self.namespace)
                ).fetchall()

        for src, tgt, rel_type, data in rows:
            data = data or {}
            if G.has_edge(src, tgt):
                # Collapse multi-relation edges (nx.Graph does not support parallels).
                # Combine keywords and descriptions to preserve ranking signals.
                attrs = G.edges[src, tgt]
                for key in ("keywords", "description"):
                    old = str(attrs.get(key, "") or "")
                    new = str(data.get(key, "") or "")
                    if new and new not in old:
                        attrs[key] = (old + " | " + new).strip(" |") if old else new
                rels = attrs.setdefault("relation_types", [])
                if rel_type and rel_type not in rels:
                    rels.append(rel_type)
            else:
                G.add_edge(
                    src,
                    tgt,
                    keywords=data.get("keywords", "") or "",
                    description=data.get("description", "") or "",
                    relation_types=[rel_type] if rel_type else [],
                )
        nodes = await self.nodes()
        G.add_nodes_from(nodes)
        _networkx_graph_cache[ns] = G
        logger.info(
            f"NetworkX graph built and cached: {G.number_of_nodes()} nodes, {G.number_of_edges()} edges (ns={ns})"
        )
        return G

    async def get_node(self, node_id: str) -> dict | None:
        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_prefix = self.namespace[:-1] + "%"
                query = select(GraphNode.data).where(
                    GraphNode.namespace.like(ns_prefix), GraphNode.node_id == node_id
                )
            else:
                query = select(GraphNode.data).where(
                    GraphNode.namespace == self.namespace, GraphNode.node_id == node_id
                )
            result = session.execute(query).first()
            if result:
                return result[0]
            return None

    async def get_nodes(self, node_ids: list[str]) -> list[dict | None]:
        if not node_ids:
            return []

        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_prefix = self.namespace[:-1] + "%"
                stmt = select(GraphNode.node_id, GraphNode.data).where(
                    GraphNode.namespace.like(ns_prefix), GraphNode.node_id.in_(node_ids)
                )
            else:
                stmt = select(GraphNode.node_id, GraphNode.data).where(
                    GraphNode.namespace == self.namespace, GraphNode.node_id.in_(node_ids)
                )
            results = session.execute(stmt).all()

            lookup = {r.node_id: r.data for r in results}
            return [lookup.get(nid) for nid in node_ids]

    async def get_edge(
        self, source_node_id: str, target_node_id: str, edge_type: str | None = None
    ) -> dict | None:
        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_prefix = self.namespace[:-1] + "%"
                stmt = select(GraphEdge.data).where(
                    GraphEdge.namespace.like(ns_prefix),
                    GraphEdge.source_id == source_node_id,
                    GraphEdge.target_id == target_node_id,
                )
            else:
                stmt = select(GraphEdge.data).where(
                    GraphEdge.namespace == self.namespace,
                    GraphEdge.source_id == source_node_id,
                    GraphEdge.target_id == target_node_id,
                )
            if edge_type:
                stmt = stmt.where(GraphEdge.relation_type == edge_type.upper())
            result = session.execute(stmt).first()
            if result:
                return result[0]
            return None

    async def get_edges(self, edge_pairs: list[tuple[str, str, str]]) -> list[dict | None]:
        """Fetch edge data for a list of (source_id, target_id, relation_type) triples."""
        if not edge_pairs:
            return []

        from sqlalchemy import tuple_

        with self.Session() as session:
            if self.namespace.endswith("_*"):
                ns_prefix = self.namespace[:-1] + "%"
                stmt = select(
                    GraphEdge.source_id,
                    GraphEdge.target_id,
                    GraphEdge.relation_type,
                    GraphEdge.data,
                ).where(
                    GraphEdge.namespace.like(ns_prefix),
                    tuple_(GraphEdge.source_id, GraphEdge.target_id, GraphEdge.relation_type).in_(
                        edge_pairs
                    ),
                )
            else:
                stmt = select(
                    GraphEdge.source_id,
                    GraphEdge.target_id,
                    GraphEdge.relation_type,
                    GraphEdge.data,
                ).where(
                    GraphEdge.namespace == self.namespace,
                    tuple_(GraphEdge.source_id, GraphEdge.target_id, GraphEdge.relation_type).in_(
                        edge_pairs
                    ),
                )
            results = session.execute(stmt).all()

            lookup = {}
            for r in results:
                lookup[(r.source_id, r.target_id, r.relation_type)] = r.data
            return [lookup.get(pair) for pair in edge_pairs]

    async def get_all_nodes_data(self) -> dict[str, dict]:
        """Fetch all node data for the namespace instantly, bypassing IN() clauses."""
        with self.Session() as session:
            stmt = select(GraphNode.node_id, GraphNode.data).where(
                GraphNode.namespace == self.namespace
            )
            results = session.execute(stmt).all()
            return {r.node_id: r.data for r in results}

    async def get_all_edges_data(self) -> dict[tuple[str, str, str], dict]:
        """Fetch all edge data for the namespace instantly, bypassing IN() clauses."""
        with self.Session() as session:
            stmt = select(
                GraphEdge.source_id, GraphEdge.target_id, GraphEdge.relation_type, GraphEdge.data
            ).where(GraphEdge.namespace == self.namespace)
            results = session.execute(stmt).all()
            return {(r.source_id, r.target_id, r.relation_type): r.data for r in results}

    async def has_node(self, node_id: str) -> bool:
        with self.Session() as session:
            stmt = (
                select(1)
                .where(GraphNode.namespace == self.namespace, GraphNode.node_id == node_id)
                .limit(1)
            )
            return session.execute(stmt).scalar() is not None

    async def has_edge(self, source_node_id: str, target_node_id: str) -> bool:
        with self.Session() as session:
            stmt = (
                select(1)
                .where(
                    GraphEdge.namespace == self.namespace,
                    GraphEdge.source_id == source_node_id,
                    GraphEdge.target_id == target_node_id,
                )
                .limit(1)
            )
            return session.execute(stmt).scalar() is not None

    async def upsert(self, graph: nx.Graph):
        def _sync_upsert():
            # logger.info(f"Upserting graph with {graph.number_of_nodes()} nodes...")
            if graph.number_of_nodes() == 0:
                return

            with self.Session() as session:
                upsert_graph(session, self.namespace, graph)
                session.commit()

        await run_in_executor(_sync_upsert)
        self.invalidate_graph_cache()

    async def delete_orphan_nodes(self):
        """Delete nodes that have no evidence remaining."""
        await self.remove_orphans()

    async def delete_orphan_edges(self):
        """Delete edges that have no evidence remaining."""
        # remove_orphans handles both
        pass

    async def delete_evidence_by_doc_ids(self, doc_ids: list[str]):
        if not doc_ids:
            return

        with self.Session() as session:
            stmt_node = text("""
                DELETE FROM graph_node_evidence
                WHERE namespace = :namespace AND doc_id = ANY(:doc_ids)
            """)
            result_node = session.execute(
                stmt_node, {"namespace": self.namespace, "doc_ids": doc_ids}
            )

            stmt_edge = text("""
                DELETE FROM graph_edge_evidence
                WHERE namespace = :namespace AND doc_id = ANY(:doc_ids)
            """)
            result_edge = session.execute(
                stmt_edge, {"namespace": self.namespace, "doc_ids": doc_ids}
            )

            stmt_recalc_nodes = text("""
                WITH remaining AS (
                    SELECT node_id, array_agg(DISTINCT c) as new_chunk_ids
                    FROM graph_node_evidence, unnest(chunk_ids) as c
                    WHERE namespace = :namespace
                    GROUP BY node_id
                )
                UPDATE graph_nodes gn
                SET data = jsonb_set(gn.data, '{chunk_ids}', to_jsonb(r.new_chunk_ids))
                FROM remaining r
                WHERE gn.namespace = :namespace AND gn.node_id = r.node_id;
            """)
            session.execute(stmt_recalc_nodes, {"namespace": self.namespace})

            stmt_recalc_edges = text("""
                WITH remaining AS (
                    SELECT source_id, target_id, array_agg(DISTINCT c) as new_chunk_ids
                    FROM graph_edge_evidence, unnest(chunk_ids) as c
                    WHERE namespace = :namespace
                    GROUP BY source_id, target_id
                )
                UPDATE graph_edges ge
                SET data = jsonb_set(ge.data, '{chunk_ids}', to_jsonb(r.new_chunk_ids))
                FROM remaining r
                WHERE ge.namespace = :namespace AND ge.source_id = r.source_id AND ge.target_id = r.target_id;
            """)
            session.execute(stmt_recalc_edges, {"namespace": self.namespace})

            logger.info(
                f"Explicitly deleted evidence for {len(doc_ids)} docs: {result_node.rowcount} node evidence, {result_edge.rowcount} edge evidence."
            )
            session.commit()
        self.invalidate_graph_cache()

    async def upsert_node(self, node_id: str, node_data: dict[str, str]):
        with self.Session() as session:
            _upsert_node_with_evidence(session, self.namespace, node_id, node_data)
            session.commit()
        self.invalidate_graph_cache()

    async def upsert_edge(
        self, source_node_id: str, target_node_id: str, edge_data: dict[str, str]
    ):
        with self.Session() as session:
            _upsert_edge_with_evidence(
                session,
                self.namespace,
                source_node_id,
                target_node_id,
                edge_data,
            )
            session.commit()
        self.invalidate_graph_cache()

    async def node_degree(self, node_id: str) -> int:
        with self.Session() as session:
            stmt = text("""
                SELECT count(*) FROM graph_edges
                WHERE namespace = :namespace
                AND (source_id = :node_id OR target_id = :node_id)
            """)
            result = session.execute(
                stmt, {"namespace": self.namespace, "node_id": node_id}
            ).scalar()
            return result

    async def edge_degree(self, src_id: str, tgt_id: str) -> int:
        degree_src = await self.node_degree(src_id)
        degree_tgt = await self.node_degree(tgt_id)
        return degree_src + degree_tgt

    async def get_node_edges(self, source_node_id: str) -> list[tuple[str, str]]:
        with self.Session() as session:
            stmt = text("""
                SELECT source_id, target_id FROM graph_edges
                WHERE namespace = :namespace
                AND source_id = :node_id
            """)
            result = session.execute(
                stmt, {"namespace": self.namespace, "node_id": source_node_id}
            ).fetchall()
            return [(row[0], row[1]) for row in result]

    async def get_node_edges_batch(self, source_node_ids: list[str]) -> list[list[tuple[str, str]]]:
        if not source_node_ids:
            return []

        with self.Session() as session:
            stmt = text("""
                SELECT source_id, target_id FROM graph_edges
                WHERE namespace = :namespace
                AND source_id = ANY(:node_ids)
            """)
            result = session.execute(
                stmt, {"namespace": self.namespace, "node_ids": source_node_ids}
            ).fetchall()

            # Group by source_id
            edges_by_source = {nid: [] for nid in source_node_ids}
            for row in result:
                src, tgt = row[0], row[1]
                if src in edges_by_source:
                    edges_by_source[src].append((src, tgt))

            return [edges_by_source[nid] for nid in source_node_ids]

    async def delete_by_doc_id(self, doc_id: str):
        # No manual deletion needed for global nodes/edges as they don't have doc_id.
        # Evidence tables have FK with CASCADE.

        # After evidence is deleted (via cascade from rag_documents), we should clean up orphans.
        # After evidence is deleted (via cascade from rag_documents), we should clean up orphans.
        await self.remove_orphans()

    async def remove_orphans(self):
        logger.info("Starting orphan removal (Garbage Collection)...")
        with self.Session() as session:
            # 1. Delete Orphan Edges
            stmt_delete_edges = text("""
                DELETE FROM graph_edges ge
                WHERE namespace = :namespace
                AND NOT EXISTS (
                    SELECT 1 FROM graph_edge_evidence gee
                    WHERE gee.namespace = ge.namespace
                    AND gee.source_id = ge.source_id
                    AND gee.target_id = ge.target_id
                    AND gee.relation_type = ge.relation_type
                )
            """)
            result_edges = session.execute(stmt_delete_edges, {"namespace": self.namespace})
            logger.info(f"Deleted {result_edges.rowcount} orphan edges.")

            # 2. Delete Orphan Nodes
            stmt_delete_nodes = text("""
                DELETE FROM graph_nodes gn
                WHERE namespace = :namespace
                AND NOT EXISTS (
                    SELECT 1 FROM graph_node_evidence gne
                    WHERE gne.namespace = gn.namespace
                    AND gne.node_id = gn.node_id
                )
                AND NOT EXISTS (
                    SELECT 1 FROM graph_edges ge
                    WHERE ge.namespace = gn.namespace
                    AND (ge.source_id = gn.node_id OR ge.target_id = gn.node_id)
                )
            """)
            result_nodes = session.execute(stmt_delete_nodes, {"namespace": self.namespace})
            logger.info(f"Deleted {result_nodes.rowcount} orphan nodes.")

            session.commit()
        self.invalidate_graph_cache()

    async def delete_node(self, node_id: str):
        # Direct DB deletion
        with self.Session() as session:
            session.execute(
                delete(GraphNode).where(
                    GraphNode.namespace == self.namespace,
                    GraphNode.node_id == node_id,
                )
            )
            # Also delete edges
            session.execute(
                delete(GraphEdge).where(
                    GraphEdge.namespace == self.namespace,
                    (GraphEdge.source_id == node_id) | (GraphEdge.target_id == node_id),
                )
            )
            session.commit()
        self.invalidate_graph_cache()

    async def nodes(self):
        # Streaming result
        with self.Session() as session:
            result = session.execute(
                select(GraphNode.node_id).where(GraphNode.namespace == self.namespace)
            )
            return [row[0] for row in result]

    async def edges(self):
        """Return all edges as (source_id, target_id, relation_type) triples."""
        with self.Session() as session:
            result = session.execute(
                select(GraphEdge.source_id, GraphEdge.target_id, GraphEdge.relation_type).where(
                    GraphEdge.namespace == self.namespace
                )
            )
            return [(row[0], row[1], row[2]) for row in result]

from pgvector.sqlalchemy import Vector
from sqlalchemy import Column, Computed, DateTime, ForeignKeyConstraint, Index, Integer, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import mapped_column

from pathyderm.db.base import Base


# Define models for storage
class RagDocument(Base):
    __tablename__ = "rag_documents"
    namespace = Column(Text, primary_key=True)
    id = Column(Text, primary_key=True)
    content = Column(Text)
    meta = Column(JSONB)
    created_at = Column(DateTime, server_default=func.now())
    parent_doc_id = Column(Integer)
    title = mapped_column(
        Text, Computed("(meta ->> 'filename'::text)", persisted=True), deferred=True
    )
    content_type = mapped_column(
        Text, Computed("(meta ->> 'document_type'::text)", persisted=True), deferred=True
    )
    content_tsv = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('portuguese'::regconfig, COALESCE(content, ''::text))", persisted=True
        ),
        deferred=True,
    )

    __table_args__ = (
        Index("gin_rag_documents_meta", "meta", postgresql_using="gin"),
        Index("idx_rag_documents_created_at", "created_at"),
        Index("idx_rag_documents_parent_doc_id", "parent_doc_id"),
        Index("idx_rag_documents_fts", "content_tsv", postgresql_using="gin"),
        Index(
            "idx_rag_documents_content_trgm",
            "content",
            postgresql_using="gin",
            postgresql_ops={"content": "gin_trgm_ops"},
        ),
        ForeignKeyConstraint(
            ["parent_doc_id"],
            ["documents.id"],
            ondelete="CASCADE",
        ),
    )


class ChunkEmbedding(Base):
    __tablename__ = "chunk_embeddings"
    namespace = Column(Text, primary_key=True)
    doc_id = Column(Text, primary_key=True)
    chunk_index = Column(Integer, primary_key=True)
    chunk_id = Column(Text)
    embedding = Column(Vector)
    page_number = Column(Integer, nullable=True)
    # content = Column(Text) # Removed for storage optimization
    chunk_ids = Column(ARRAY(Text), server_default="{}")
    model_name = Column(
        Text, nullable=False, primary_key=True, server_default="text-embedding-3-small"
    )
    meta = Column(JSONB)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("gin_chunk_embeddings_chunk_ids", "chunk_ids", postgresql_using="gin"),
        Index("gin_chunk_embeddings_meta", "meta", postgresql_using="gin"),
        Index("idx_chunk_embeddings_doc", "namespace", "doc_id"),
        Index("idx_chunk_embeddings_page", "namespace", "doc_id", "page_number"),
        ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            ondelete="CASCADE",
        ),
    )


class NodeEmbedding(Base):
    __tablename__ = "node_embeddings"
    namespace = Column(Text, primary_key=True)
    node_id = Column(Text, primary_key=True)
    embedding = Column(Vector)
    model_name = Column(
        Text, nullable=False, primary_key=True, server_default="text-embedding-3-small"
    )
    meta = Column(JSONB)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("gin_node_embeddings_meta", "meta", postgresql_using="gin"),
        ForeignKeyConstraint(
            ["namespace", "node_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            ondelete="CASCADE",
        ),
    )


class EdgeEmbedding(Base):
    __tablename__ = "edge_embeddings"
    namespace = Column(Text, primary_key=True)
    source_id = Column(Text, primary_key=True)
    target_id = Column(Text, primary_key=True)
    relation_type = Column(Text, primary_key=True, server_default="related")
    embedding = Column(Vector)
    model_name = Column(
        Text, nullable=False, primary_key=True, server_default="text-embedding-3-small"
    )
    meta = Column(JSONB)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        ForeignKeyConstraint(
            ["namespace", "source_id", "target_id", "relation_type"],
            [
                "graph_edges.namespace",
                "graph_edges.source_id",
                "graph_edges.target_id",
                "graph_edges.relation_type",
            ],
            ondelete="CASCADE",
        ),
    )


class GraphNode(Base):
    __tablename__ = "graph_nodes"
    namespace = Column(Text, primary_key=True)
    node_id = Column(Text, primary_key=True)
    data = Column(JSONB)
    source = Column(Text, nullable=True)
    chunk_ids = Column(JSONB, nullable=True)

    __table_args__ = (Index("gin_graph_nodes_data", "data", postgresql_using="gin"),)


class GraphEdge(Base):
    __tablename__ = "graph_edges"
    namespace = Column(Text, primary_key=True)
    source_id = Column(Text, primary_key=True)
    target_id = Column(Text, primary_key=True)
    relation_type = Column(Text, primary_key=True, default="related")
    data = Column(JSONB)
    source = Column(Text, nullable=True)
    chunk_ids = Column(JSONB, nullable=True)

    __table_args__ = (
        Index("gin_graph_edges_data", "data", postgresql_using="gin"),
        Index("idx_graph_edges_source", "namespace", "source_id"),
        Index("idx_graph_edges_target", "namespace", "target_id"),
        ForeignKeyConstraint(
            ["namespace", "source_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            name="graph_edges_source_fkey",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["namespace", "target_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            name="graph_edges_target_fkey",
            ondelete="CASCADE",
        ),
    )


class GraphNodeEvidence(Base):
    __tablename__ = "graph_node_evidence"
    namespace = Column(Text, primary_key=True)
    node_id = Column(Text, primary_key=True)
    doc_id = Column(Text, primary_key=True)
    chunk_ids = Column(ARRAY(Text))  # DDL says text[], SQLAlchemy ARRAY(Text)
    data = Column(JSONB)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("gin_graph_node_evidence_chunk_ids", "chunk_ids", postgresql_using="gin"),
        Index("idx_graph_node_evidence_doc", "namespace", "doc_id"),
        Index("idx_graph_node_evidence_node", "namespace", "node_id"),
        ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["namespace", "node_id"],
            ["graph_nodes.namespace", "graph_nodes.node_id"],
            ondelete="CASCADE",
        ),
    )


class GraphEdgeEvidence(Base):
    __tablename__ = "graph_edge_evidence"
    namespace = Column(Text, primary_key=True)
    source_id = Column(Text, primary_key=True)
    target_id = Column(Text, primary_key=True)
    relation_type = Column(Text, primary_key=True, default="related")
    doc_id = Column(Text, primary_key=True)
    chunk_ids = Column(ARRAY(Text))  # DDL says text[]
    data = Column(JSONB)
    created_at = Column(DateTime, server_default=func.now())

    __table_args__ = (
        Index("gin_graph_edge_evidence_chunk_ids", "chunk_ids", postgresql_using="gin"),
        Index("idx_graph_edge_evidence_doc", "namespace", "doc_id"),
        Index("idx_graph_edge_evidence_source", "namespace", "source_id"),
        Index("idx_graph_edge_evidence_target", "namespace", "target_id"),
        ForeignKeyConstraint(
            ["namespace", "doc_id"],
            ["rag_documents.namespace", "rag_documents.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["namespace", "source_id", "target_id", "relation_type"],
            [
                "graph_edges.namespace",
                "graph_edges.source_id",
                "graph_edges.target_id",
                "graph_edges.relation_type",
            ],
            ondelete="CASCADE",
            onupdate="CASCADE",
        ),
    )

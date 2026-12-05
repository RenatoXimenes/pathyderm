"""Compatibility imports for the original PostgreSQL KG models."""

from pathyderm.db.base import Base as Base
from pathyderm.db.models.knowledge_graph import (
    ChunkEmbedding as ChunkEmbedding,
)
from pathyderm.db.models.knowledge_graph import (
    EdgeEmbedding as EdgeEmbedding,
)
from pathyderm.db.models.knowledge_graph import (
    GraphEdge as GraphEdge,
)
from pathyderm.db.models.knowledge_graph import (
    GraphEdgeEvidence as GraphEdgeEvidence,
)
from pathyderm.db.models.knowledge_graph import (
    GraphNode as GraphNode,
)
from pathyderm.db.models.knowledge_graph import (
    GraphNodeEvidence as GraphNodeEvidence,
)
from pathyderm.db.models.knowledge_graph import (
    NodeEmbedding as NodeEmbedding,
)
from pathyderm.db.models.knowledge_graph import (
    RagDocument as RagDocument,
)
from pathyderm.db.session import get_engine, normalize_database_url


def get_db_engine(url: str | None = None):
    """Return the shared engine for the configured database."""
    engine = get_engine()
    if url is not None and normalize_database_url(url) != engine.url:
        raise ValueError("The KG database URL must match DATABASE_URL.")
    return engine

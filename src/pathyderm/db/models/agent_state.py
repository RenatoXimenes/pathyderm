"""Tables used by the agent's SQL-based instruction and session persistence."""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Index,
    Integer,
    String,
    Table,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from pathyderm.db.base import Base

Table(
    "agent_instructions",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("scope", Text, nullable=False),
    Column("namespace", Text),
    Column("folder_id", Text),
    Column("content", Text, nullable=False),
    Column("priority", Integer, server_default=text("0")),
    Column("active", Boolean, server_default=text("true")),
    Column("created_at", DateTime(timezone=True), server_default=text("now()")),
    CheckConstraint(
        "scope IN ('global', 'workspace', 'folder')", name="agent_instructions_scope_check"
    ),
    Index("idx_agent_instructions_active", "active"),
    Index("idx_agent_instructions_scope", "scope", "namespace"),
)

Table(
    "agent_namespace_memory",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("namespace", String(255), nullable=False, unique=True),
    Column("facts", JSONB, server_default=text("'[]'::jsonb")),
    Column("valid_ids", JSONB, server_default=text("'[]'::jsonb")),
    Column("created_at", DateTime, server_default=text("now()")),
    Column("updated_at", DateTime, server_default=text("now()")),
    Index("idx_agent_ns_memory_namespace", "namespace"),
)

Table(
    "agent_sessions",
    Base.metadata,
    Column("id", Integer, primary_key=True),
    Column("thread_uuid", Text, nullable=False),
    Column("namespace", Text, nullable=False),
    Column("query_original", Text),
    Column("scratchpad", JSONB, server_default=text("'{}'::jsonb")),
    Column("discovered_facts", JSONB, server_default=text("'[]'::jsonb")),
    Column("valid_document_ids", JSONB, server_default=text("'[]'::jsonb")),
    Column("messages_compact", JSONB, server_default=text("'[]'::jsonb")),
    Column("iteration_count", Integer, server_default=text("0")),
    Column("status", Text, server_default="active"),
    Column("created_at", DateTime(timezone=True), server_default=text("now()")),
    Column("updated_at", DateTime(timezone=True), server_default=text("now()")),
    Index("idx_agent_sessions_status", "status"),
    Index("idx_agent_sessions_thread", "thread_uuid"),
)

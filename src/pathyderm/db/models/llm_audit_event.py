"""
LLMAuditEventModel — persistence of the `llm_audit_events` table.

Each call LLM (via `pathrag.llm.dispatcher.dispatch`) issues an event that
It's recorded in this table. It allows you to track: who called, what model, how much it cost,
status (ok/partial/error/cancelled), nesting via parent_trace_id.

Schema versioned via Alembic — see alembic/versions/.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    DateTime,
    Index,
    Integer,
    Numeric,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from pathyderm.db.base import Base


class LLMAuditEventModel(Base):
    """Audit trail of all call LLM in Pathyderm."""

    __tablename__ = "llm_audit_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    # Semantic identification
    role: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    setting_used: Mapped[str] = mapped_column(String(128), nullable=False)

    # Resolution
    provider: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    # Privacy: Prompt hash only
    prompt_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)

    # Metrics
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric(precision=10, scale=6), nullable=True)

    # Rastreabilidade
    trace_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    parent_trace_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)

    # Status
    status: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    error_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)

    # Extensible Metadata
    extra_metadata: Mapped[dict] = mapped_column(
        JSON, default=dict, server_default=text("'{}'::json"), nullable=False
    )

    __table_args__ = (
        Index("ix_llm_audit_created_at_desc", created_at.desc()),
        Index("ix_llm_audit_trace_parent", trace_id, parent_trace_id),
        Index("ix_llm_audit_provider_model_status", provider, model, status),
    )

    def __repr__(self) -> str:
        return (
            f"<LLMAuditEvent {self.role}/{self.provider}:{self.model} "
            f"status={self.status} latency={self.latency_ms}ms>"
        )

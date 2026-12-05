"""
Router /audit/llm-calls — audited LLM call inspection.

Endpoints:
    GET /audit/llm-calls — paginated list with filters
    GET /audit/llm-calls/{id} — details of a call
    GET /audit/llm-calls/{id}/tree — call tree (with parent_trace_id)
    GET /audit/llm-calls/stats — aggregates (total cost, lateency p95, etc.)
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from pathyderm.db.models import LLMAuditEventModel
from pathyderm.db.session import get_session

router = APIRouter(prefix="/audit/llm-calls", tags=["audit"])


def _session_dep() -> Session:
    with get_session() as s:
        yield s


@router.get("")
def list_llm_calls(
    session: Session = Depends(_session_dep),
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    role: str | None = None,
    provider: str | None = None,
    model: str | None = None,
    status: str | None = None,
    trace_id: str | None = None,
    parent_trace_id: str | None = None,
    since_minutes: int | None = Query(None, description="Filters the last N minutes"),
) -> dict[str, Any]:
    """Paged list with filters."""
    query = select(LLMAuditEventModel).order_by(LLMAuditEventModel.created_at.desc())

    if role:
        query = query.where(LLMAuditEventModel.role == role)
    if provider:
        query = query.where(LLMAuditEventModel.provider == provider)
    if model:
        query = query.where(LLMAuditEventModel.model == model)
    if status:
        query = query.where(LLMAuditEventModel.status == status)
    if trace_id:
        query = query.where(LLMAuditEventModel.trace_id == trace_id)
    if parent_trace_id:
        query = query.where(LLMAuditEventModel.parent_trace_id == parent_trace_id)
    if since_minutes:
        cutoff = datetime.now(UTC) - timedelta(minutes=since_minutes)
        query = query.where(LLMAuditEventModel.created_at >= cutoff)

    # Total (for paging)
    count_query = select(func.count()).select_from(query.subquery())
    total = session.execute(count_query).scalar_one()

    rows = session.execute(query.offset(offset).limit(limit)).scalars().all()

    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_event_to_dict(r) for r in rows],
    }


@router.get("/stats")
def stats(
    session: Session = Depends(_session_dep),
    since_minutes: int = Query(60, ge=1, le=10080),
) -> dict[str, Any]:
    """Aggregations over the period."""
    cutoff = datetime.now(UTC) - timedelta(minutes=since_minutes)

    # Total + breakdowns
    base = select(LLMAuditEventModel).where(LLMAuditEventModel.created_at >= cutoff)

    total = session.execute(select(func.count()).select_from(base.subquery())).scalar_one()

    by_status = session.execute(
        select(LLMAuditEventModel.status, func.count())
        .where(LLMAuditEventModel.created_at >= cutoff)
        .group_by(LLMAuditEventModel.status)
    ).all()

    by_provider = session.execute(
        select(LLMAuditEventModel.provider, func.count())
        .where(LLMAuditEventModel.created_at >= cutoff)
        .group_by(LLMAuditEventModel.provider)
    ).all()

    by_role = session.execute(
        select(LLMAuditEventModel.role, func.count(), func.sum(LLMAuditEventModel.cost_usd))
        .where(LLMAuditEventModel.created_at >= cutoff)
        .group_by(LLMAuditEventModel.role)
    ).all()

    total_cost = (
        session.execute(
            select(func.sum(LLMAuditEventModel.cost_usd)).where(
                LLMAuditEventModel.created_at >= cutoff
            )
        ).scalar_one()
        or 0
    )

    total_input_tokens = (
        session.execute(
            select(func.sum(LLMAuditEventModel.input_tokens)).where(
                LLMAuditEventModel.created_at >= cutoff
            )
        ).scalar_one()
        or 0
    )

    total_output_tokens = (
        session.execute(
            select(func.sum(LLMAuditEventModel.output_tokens)).where(
                LLMAuditEventModel.created_at >= cutoff
            )
        ).scalar_one()
        or 0
    )

    # Latency p50, p95
    latency_q = session.execute(
        select(
            func.percentile_cont(0.5).within_group(LLMAuditEventModel.latency_ms),
            func.percentile_cont(0.95).within_group(LLMAuditEventModel.latency_ms),
        ).where(LLMAuditEventModel.created_at >= cutoff)
    ).first()
    p50 = float(latency_q[0] or 0) if latency_q else 0
    p95 = float(latency_q[1] or 0) if latency_q else 0

    return {
        "since_minutes": since_minutes,
        "total_calls": total,
        "total_cost_usd": float(total_cost),
        "total_input_tokens": int(total_input_tokens),
        "total_output_tokens": int(total_output_tokens),
        "latency_ms_p50": p50,
        "latency_ms_p95": p95,
        "by_status": {s: c for s, c in by_status},
        "by_provider": {p: c for p, c in by_provider},
        "by_role": [
            {"role": r, "count": c, "cost_usd": float(cost or 0)} for r, c, cost in by_role
        ],
    }


@router.get("/{event_id}")
def get_event(event_id: str, session: Session = Depends(_session_dep)) -> dict[str, Any]:
    """Details of an event."""
    try:
        uid = uuid.UUID(event_id)
    except ValueError as exc:
        raise HTTPException(400, f"Invalid event_id: {exc}")

    row = session.get(LLMAuditEventModel, uid)
    if not row:
        raise HTTPException(404, f"Event {event_id} not found")
    return _event_to_dict(row)


@router.get("/{event_id}/tree")
def get_tree(event_id: str, session: Session = Depends(_session_dep)) -> dict[str, Any]:
    """Related call tree via trace_id/parent_trace_id."""
    try:
        uid = uuid.UUID(event_id)
    except ValueError as exc:
        raise HTTPException(400, f"Invalid event_id: {exc}")

    root = session.get(LLMAuditEventModel, uid)
    if not root:
        raise HTTPException(404, f"Event {event_id} not found")

    # Find all calls with even trace_id or that have trace_id as parent
    related_query = (
        select(LLMAuditEventModel)
        .where(
            (LLMAuditEventModel.trace_id == root.trace_id)
            | (LLMAuditEventModel.parent_trace_id == root.trace_id)
        )
        .order_by(LLMAuditEventModel.created_at)
    )

    related = session.execute(related_query).scalars().all()

    return {
        "root": _event_to_dict(root),
        "related": [_event_to_dict(r) for r in related],
    }


def _event_to_dict(event: LLMAuditEventModel) -> dict[str, Any]:
    return {
        "id": str(event.id),
        "created_at": event.created_at.isoformat(),
        "role": event.role,
        "setting_used": event.setting_used,
        "provider": event.provider,
        "model": event.model,
        "prompt_hash": event.prompt_hash,
        "input_tokens": event.input_tokens,
        "output_tokens": event.output_tokens,
        "latency_ms": event.latency_ms,
        "cost_usd": float(event.cost_usd) if event.cost_usd else None,
        "trace_id": event.trace_id,
        "parent_trace_id": event.parent_trace_id,
        "status": event.status,
        "error_type": event.error_type,
        "error_message": event.error_message,
        "extra_metadata": event.extra_metadata,
    }

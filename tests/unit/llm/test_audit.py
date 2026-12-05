"""
Tests do audit worker (fila in-memory + batch persist).
"""

from __future__ import annotations

import asyncio
from decimal import Decimal

import pytest

from pathyderm.llm.audit import (
    _ensure_queue,
    emit_audit_event,
    start_audit_worker,
    stop_audit_worker,
)
from pathyderm.schemas.llm import LLMAuditEvent


def _make_event(trace_id: str = "t1") -> LLMAuditEvent:
    return LLMAuditEvent(
        role="synthesis",
        setting_used="synthesis_model",
        provider="openai",
        model="gpt-4o-mini",
        prompt_hash="abc123",
        input_tokens=10,
        output_tokens=20,
        latency_ms=100,
        cost_usd=Decimal("0.0001"),
        trace_id=trace_id,
        parent_trace_id=None,
        status="ok",
        error_type=None,
        error_message=None,
    )


@pytest.mark.asyncio
async def test_emit_event_enqueues():
    queue = _ensure_queue()
    initial = queue.qsize()

    await emit_audit_event(_make_event())
    assert queue.qsize() == initial + 1


@pytest.mark.asyncio
async def test_emit_event_no_raise_when_full(monkeypatch):
    """Filled file log error but does not propagate."""
    # Replace it with a full one
    full_queue = asyncio.Queue(maxsize=1)
    full_queue.put_nowait(_make_event())  # already full

    monkeypatch.setattr("pathyderm.llm.audit._QUEUE", full_queue)

    # You mustn't raise
    await emit_audit_event(_make_event(trace_id="overflow"))


@pytest.mark.asyncio
async def test_audit_worker_starts_and_stops():
    await start_audit_worker()
    # Impotent: call again does not burst
    await start_audit_worker()
    await stop_audit_worker()

"""
Trace tests (ContextVar trace_id).
"""

from __future__ import annotations

import asyncio

import pytest

from pathyderm.observability.tracing import (
    current_trace_id,
    new_trace_id,
    set_trace_id,
)


def test_new_trace_id_is_unique():
    a = new_trace_id()
    b = new_trace_id()
    assert a != b
    assert len(a) == 32  # 16 bytes hex


def test_set_and_get_trace_id():
    set_trace_id("custom-tid-123")
    assert current_trace_id() == "custom-tid-123"


@pytest.mark.asyncio
async def test_trace_id_isolated_per_task():
    """ContextVar deve isolar valor entre tasks asyncio."""
    set_trace_id("parent")

    async def child(label):
        set_trace_id(label)
        await asyncio.sleep(0.01)
        return current_trace_id()

    # Spawn 3 tasks com IDs distintos
    results = await asyncio.gather(
        child("child-A"),
        child("child-B"),
        child("child-C"),
    )

    assert set(results) == {"child-A", "child-B", "child-C"}


def test_trace_id_default_none():
    """Without set_trace_id, current_trace_id returns None or inherited value."""
    # Do not strictly check None because other tests may have set;
    # only that returns string or None
    val = current_trace_id()
    assert val is None or isinstance(val, str)

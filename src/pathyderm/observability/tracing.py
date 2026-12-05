"""
Trace ID via ContextVar — propagated by asyncio.

In FastAPI, configured by middleware (to be created in PR 8 when moving api/main.py).
In CLI/scripts, explicitly generated via `new_trace_id()`.
"""

from __future__ import annotations

import secrets
from contextvars import ContextVar

_trace_id: ContextVar[str | None] = ContextVar("trace_id", default=None)


def current_trace_id() -> str | None:
    """Returns current trace_id (or None if not set)."""
    return _trace_id.get()


def new_trace_id() -> str:
    """Generates a new trace_id (16 bytes hex)."""
    return secrets.token_hex(16)


def set_trace_id(tid: str) -> None:
    """Sets trace_id in the current context."""
    _trace_id.set(tid)

"""
Pathyderm — observability
==========================

Structured logging + tracing + metrics. Centralize logger configuration
and propagates `trace_id` throughout the request.

It is not specific to LLM (audit LLM is in `pathrag.llm.audit`).
"""

from pathyderm.observability.logging import configure_logging, get_logger
from pathyderm.observability.tracing import current_trace_id, new_trace_id, set_trace_id

__all__ = [
    "configure_logging",
    "current_trace_id",
    "get_logger",
    "new_trace_id",
    "set_trace_id",
]

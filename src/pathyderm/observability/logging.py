"""
Structured logging with automatic trace_id.

Usage:
    from pathyderm.observability import configure_logging, get_logger
    configure_logging(level="INFO")
    log = get_logger(__name__)
    log.info("query_started", extra={"chat_id": "123"})
"""

from __future__ import annotations

import logging
import sys

from pathyderm.observability.tracing import current_trace_id


class TraceIdFilter(logging.Filter):
    """Inject trace_id into LogRecord."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.trace_id = current_trace_id() or "-"
        return True


_FORMAT = "%(asctime)s %(levelname)-5s [trace=%(trace_id)s] %(name)s: %(message)s"


def configure_logging(level: str = "INFO") -> None:
    """Set root logger once in the app boot."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(_FORMAT))
    handler.addFilter(TraceIdFilter())

    root = logging.getLogger()
    # Remove previous handlers (dempotence)
    for h in list(root.handlers):
        root.removeHandler(h)
    root.addHandler(handler)
    root.setLevel(level.upper())


def get_logger(name: str) -> logging.Logger:
    """Shortcut to `logging.getLogger(name)` that guarantees TraceIdFilter."""
    log = logging.getLogger(name)
    if not any(isinstance(f, TraceIdFilter) for f in log.filters):
        log.addFilter(TraceIdFilter())
    return log

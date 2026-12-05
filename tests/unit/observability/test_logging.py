"""
Logging tests structured with trace_id.
"""

from __future__ import annotations

import logging

from pathyderm.observability.logging import (
    TraceIdFilter,
    configure_logging,
    get_logger,
)
from pathyderm.observability.tracing import set_trace_id


def test_trace_id_filter_injects_attribute():
    """TraceIdFilter adiciona record.trace_id."""
    filt = TraceIdFilter()
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname="",
        lineno=0,
        msg="hello",
        args=(),
        exc_info=None,
    )
    set_trace_id("inj-trace")
    assert filt.filter(record) is True
    assert record.trace_id == "inj-trace"


def test_get_logger_attaches_filter():
    log = get_logger("test_logger_xyz")
    assert any(isinstance(f, TraceIdFilter) for f in log.filters)


def test_configure_logging_idempotent():
    """Calling 2x doesn't duplicate handlers."""
    configure_logging("DEBUG")
    initial = len(logging.getLogger().handlers)
    configure_logging("INFO")
    assert len(logging.getLogger().handlers) == initial

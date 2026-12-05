"""
TraceIdMiddleware — generates trace_id per request and propagates via ContextVar.

The trace_id travels with the request through all async handlers, and is used by:
- pathrag.observability.logging (TraceIdFilter)
- pathrag.llm.dispatcher (LLMRequest.trace_id mandatory)

Accept `X-Trace-Id` header from the client; if not, generate new.
Includes in response as `X-Trace-Id` for the client to correlate.
"""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from pathyderm.observability import current_trace_id, new_trace_id, set_trace_id


class TraceIdMiddleware(BaseHTTPMiddleware):
    """Middleware: guarantees trace_id in all request."""

    async def dispatch(self, request: Request, call_next) -> Response:
        # Accept from the client if it comes; otherwise it generates
        incoming = request.headers.get("X-Trace-Id")
        tid = incoming if incoming else new_trace_id()
        set_trace_id(tid)

        response = await call_next(request)
        response.headers["X-Trace-Id"] = current_trace_id() or tid
        return response

"""
FastAPI middlewares — Pathyderm.

- trace_id: generates new trace_id per request, propagates via ContextVar.
"""

from pathyderm.api.middleware.trace_id import TraceIdMiddleware

__all__ = ["TraceIdMiddleware"]

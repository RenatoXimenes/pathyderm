"""PipelineContext — runtime services injected into the pipeline.

NOT immutable (DB sessions, etc. are changeable by nature). It is a
"service locator" typed minimum, avoids pipeline importing singletons.

Contains:
- DB session / namespaces (storage)
- dispatcher (LLM calls — `dispatch(LLMRequest)`)
- trace_id (request scope)
- cancel_token (asyncio.Event que dispara em HTTP cancel/timeout)
- logger / metrics (observabilidade)
- clock (testable — `time.monotonic` injected)

DO NOT contain:
- query/history → PipelineRequest
- static knobs → PipelineConfig

Context construction is in a factory (`build_context(...)`) called in
API layer. Pipelines only receive, never build.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol


class _Dispatcher(Protocol):
    """Prodisatch narrow protocol — avoid circular import with pathyderm.llm."""

    async def __call__(self, request: Any) -> Any:  # pragma: no cover
        ...


@dataclass
class PipelineContext:
    """Runtime services injected into the pipeline.

    Changeable by nature (DB sessions, cancel events). Pipelines can read
    and cancel checks, but they shouldn't reassign fields.

    Attributes:
        trace_id: Trace ID for this request (comes from middleware)
        request_id: Request HTTP ID
        dispatcher: callable async (LLMRequest) → LLMResponse. Tipicamente
            `pathyderm.llm.dispatch`. Inject this dependency for testing.
        db_session: SQLAlchemy or None session (only-read pipelines).
            Use `with db_session.begin():` if it is to mutate.
        cancel_token: asyncio.Event set when HTTP cancels or timeout.
            Pipelines call `if ctx.cancel_token.is_set(): return` in points
            suitable (agent loop, between retrieval chunks, etc.).
        logger: logger configured with trace_id in context (use this, do not
            getLogger in pipeline scope).
        metrics: callable optional to emit metrics (latency, count, etc).
            None = no-op.
        clock: callable retornando float (monotonic seconds). Default
            `time.monotonic`. Inject the clock for tests.
        resources: type-by-convention bag for non-request resources
            fit in the fields above. Ex: `resources["legacy"] = LegacyResources(
            rag, global_config, query_param_kwargs)` pro adapter legacy.
            New pipelines should NOT use `resources` — use typed fields.
    """

    trace_id: str
    request_id: str | None = None
    dispatcher: _Dispatcher | None = None
    db_session: Any = None
    cancel_token: asyncio.Event = field(default_factory=asyncio.Event)
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("pathyderm.pipeline"))
    metrics: Callable[[str, dict[str, Any]], None] | None = None
    clock: Callable[[], float] = field(default=time.monotonic)
    resources: dict[str, Any] = field(default_factory=dict)

    def cancelled(self) -> bool:
        """Ergonomic check for `if ctx.cancelled(): return`."""
        return self.cancel_token.is_set()

"""
Pipeline middleware — wraps another Pipeline to add
cross-cutting behavior (timeout, metrics, retry, etc).

Each middleware is itself a Pipeline (implement the Protocol) that delegates to the
inner pipeline. Composition via `with_middleware(p, m1, m2)` applies in order
(m2 is more external than m1).

Design pattern: keep middleware small and single-purpose
explicit (not magic chain) — if you need 3 different features,
compose 3 middlewares.

NO function decorator (Python `@`). Pipelines are instances with state
(e.g. AgentPipeline keeps tool registry), so composition is via wrapping
instances.

Example:
    base = NaiveRagPipeline()
    timed = TimeoutMiddleware(base, seconds=30.0)
    metered = MetricsMiddleware(timed)
    register_pipeline("naive_rag", metered)
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from pathyderm.streaming.events import (
    Error,
    PipelineEvent,
    TokenDelta,
)

from . import errors as err_codes
from .config import PipelineConfig
from .context import PipelineContext
from .protocol import Pipeline
from .request import PipelineRequest


class TimeoutMiddleware:
    """Cancel the pipeline if you exceed set time budget.

    Expected use: wrap pipelines in production to impose SLA.

    Mechanism: scheduled task sets `context.cancel_token` after N seconds.
    Internal pipeline detects via self-checking cancellation. Do not force kill —
    trusts the cooperative behavior of the Pipeline contract.

    If the inner pipeline ignores cancel_token (bug), the middleware still emits
    Error (code=TIMEOUT) when detecting that budget passed and there was no Final.
    """

    def __init__(self, inner: Pipeline, seconds: float) -> None:
        if seconds <= 0:
            raise ValueError(f"timeout must be > 0, got {seconds}")
        self._inner = inner
        self._seconds = seconds

    @property
    def name(self) -> str:
        return f"{self._inner.name}+timeout({self._seconds:.0f}s)"

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        start = context.clock()
        deadline = start + self._seconds

        async def _set_cancel_after_timeout() -> None:
            await asyncio.sleep(self._seconds)
            context.cancel_token.set()

        timeout_task = asyncio.create_task(_set_cancel_after_timeout())

        terminated = False
        try:
            async for event in self._inner.run(request, config, context):
                yield event
                if isinstance(event, (Error,)) or _is_final(event):
                    terminated = True
                    break

            # Pipeline closed stream without explicit terminal event + budget passed
            if not terminated and context.clock() >= deadline:
                yield Error(
                    message=f"Pipeline timeout: {self._seconds:.0f}s budget exceeded",
                    code=err_codes.TIMEOUT,
                )
        finally:
            timeout_task.cancel()
            try:
                await timeout_task
            except (asyncio.CancelledError, BaseException):
                pass


class MetricsMiddleware:
    """Inject metrics into the `metadata` of the terminal event (Final or Error).

    Why not issue a separate status later?
    "No broadcast after terminal." So metrics go inside Final/Error
    via `metadata["pipeline_metrics"]` — preserves semantics and still stays
    readable by dashboards/audit.

    Non-terminal events (Started/Thinking/Token/etc) pass through
    unchanged — middleware is transparent to the terminal.
    """

    def __init__(self, inner: Pipeline) -> None:
        self._inner = inner

    @property
    def name(self) -> str:
        return f"{self._inner.name}+metrics"

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        start = context.clock()
        counts: dict[str, int] = {}
        token_chars = 0

        async for event in self._inner.run(request, config, context):
            ev_type = type(event).__name__
            counts[ev_type] = counts.get(ev_type, 0) + 1
            if isinstance(event, TokenDelta) and not event.reasoning:
                token_chars += len(event.content)

            # In terminal: clones the event with metrics injected into methadata
            if isinstance(event, Error) or _is_final(event):
                elapsed_ms = int((context.clock() - start) * 1000)
                metrics = {
                    "pipeline_name": self._inner.name,
                    "elapsed_ms": elapsed_ms,
                    "event_counts": dict(counts),  # copy
                    "token_chars": token_chars,
                    "terminal_ok": _is_final(event),
                }
                merged_metadata = {**(event.metadata or {}), "pipeline_metrics": metrics}
                yield _replace_metadata(event, merged_metadata)
                return

            yield event


# ---------------------------------------------------------------------------
# Composition helper
# ---------------------------------------------------------------------------
def with_middleware(pipeline: Pipeline, *middlewares) -> Pipeline:
    """Apply middleware in order (last arg is the most external).

    Ex: `with_middleware(base, MetricsMiddleware, partial(TimeoutMiddleware, seconds=30))`
    applies first Metrics (internal), then Timeout (external)
    Sees events coming now Metrics-wrapped.

    Args can be:
    - Pure class (installed with `cls(inner)`)
    - Callable returning middleware: `lambda inner: MyMiddleware(inner, foo=1)`
    """
    wrapped = pipeline
    for mw in middlewares:
        if callable(mw) and not _is_pipeline_instance(mw):
            wrapped = mw(wrapped)
        else:
            wrapped = mw(wrapped)  # type: ignore[operator]
    return wrapped


def _is_final(event: PipelineEvent) -> bool:
    """It detects terminal event of success. Lazy import to avoid circular."""
    from pathyderm.streaming.events import Final

    return isinstance(event, Final)


def _is_pipeline_instance(obj: object) -> bool:
    """Heuristics: is already an instance of Pipeline (has .name and .run)."""
    return hasattr(obj, "name") and callable(getattr(obj, "run", None))


def _replace_metadata(event: PipelineEvent, new_metadata: dict) -> PipelineEvent:
    """Clone Final/Error with updated metadata (frozen dataclass required
    New instance). Other classes have no public metadata — fallback returns
    event original.
    """
    from dataclasses import replace

    from pathyderm.streaming.events import Error, Final

    if isinstance(event, (Final, Error)):
        return replace(event, metadata=new_metadata)
    return event

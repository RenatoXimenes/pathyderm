"""
LLM Audit — persistence of `LLMAuditEvent`.

Writes events to the `llm_audit_events` table (created via Alembic in PR 9).
Persistence failure does **NOT** block the LLM call (absolute rule).

Async in-memory queue so as not to tie call latency to the DB.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Iterable

from pathyderm.schemas.llm import LLMAuditEvent

logger = logging.getLogger(__name__)

# Simple file in-memory; in production can be replaced by outbox + worker
_QUEUE: asyncio.Queue[LLMAuditEvent] | None = None
_WORKER_TASK: asyncio.Task | None = None


def _ensure_queue() -> asyncio.Queue[LLMAuditEvent]:
    global _QUEUE
    if _QUEUE is None:
        _QUEUE = asyncio.Queue(maxsize=10_000)
    return _QUEUE


async def emit_audit_event(event: LLMAuditEvent) -> None:
    """Line up an event. Non-blocker; discard full queue (logging)."""
    queue = _ensure_queue()
    try:
        queue.put_nowait(event)
    except asyncio.QueueFull:
        logger.error(
            "LLM audit queue FULL (>10k events). Dropping event trace_id=%s", event.trace_id
        )


async def start_audit_worker() -> None:
    """Starts worker in background that persists events in DB.

    Called in API (FastAPI livespan) startup.
    """
    global _WORKER_TASK
    if _WORKER_TASK is not None and not _WORKER_TASK.done():
        return
    _WORKER_TASK = asyncio.create_task(_audit_worker_loop())
    logger.info("LLM audit worker started")


async def stop_audit_worker() -> None:
    """Stops the worker (drains pending items first)."""
    global _WORKER_TASK
    if _WORKER_TASK is None:
        return
    queue = _ensure_queue()
    await queue.join()  # drain pending items
    _WORKER_TASK.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await _WORKER_TASK
    _WORKER_TASK = None
    logger.info("LLM audit worker stopped")


async def _audit_worker_loop() -> None:
    """Main loop: reads queue and persists in batches."""
    queue = _ensure_queue()
    batch: list[LLMAuditEvent] = []
    BATCH_SIZE = 50
    MAX_WAIT_S = 5.0

    while True:
        try:
            # Try to fill the batch with a timeout
            try:
                event = await asyncio.wait_for(queue.get(), timeout=MAX_WAIT_S)
                batch.append(event)
                queue.task_done()
            except TimeoutError:
                pass

            # Drains everything you've got
            while not queue.empty() and len(batch) < BATCH_SIZE:
                event = queue.get_nowait()
                batch.append(event)
                queue.task_done()

            if batch:
                await _persist_batch(batch)
                batch.clear()
        except asyncio.CancelledError:
            # Drain final
            if batch:
                await _persist_batch(batch)
            raise
        except Exception as exc:
            logger.error("LLM audit worker error: %s", exc, exc_info=True)
            batch.clear()  # avoids infinite loop of retry in the same bad batch
            await asyncio.sleep(1.0)


async def _persist_batch(batch: Iterable[LLMAuditEvent]) -> None:
    """Persist a batch of audit events to the `llm_audit_events` table."""
    events = list(batch)
    if not events:
        return
    await asyncio.to_thread(_persist_batch_sync, events)


def _persist_batch_sync(events: list[LLMAuditEvent]) -> None:
    from pathyderm.db.models.llm_audit_event import LLMAuditEventModel
    from pathyderm.db.session import SessionLocal

    rows = [
        LLMAuditEventModel(
            role=e.role,
            setting_used=e.setting_used,
            provider=e.provider,
            model=e.model,
            prompt_hash=e.prompt_hash,
            input_tokens=e.input_tokens,
            output_tokens=e.output_tokens,
            latency_ms=e.latency_ms,
            cost_usd=e.cost_usd,
            trace_id=e.trace_id,
            parent_trace_id=e.parent_trace_id,
            status=e.status.value if hasattr(e.status, "value") else str(e.status),
            error_type=e.error_type,
            error_message=(e.error_message or "")[:500] or None,
            extra_metadata=dict(e.metadata or {}),
        )
        for e in events
    ]
    with SessionLocal() as session:
        session.add_all(rows)
        session.commit()
    logger.debug("LLM audit batch persisted: %d events", len(rows))

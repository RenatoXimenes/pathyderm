"""
LLM Audit — persistence of `LLMAuditEvent`.

Issue events for the `llm_audit_events` table (created via Alembic in PR 9).
Persistence failure**NON**blocks LLM call (absolute rule).

Row in-memory async so as not to attach call latency to DB.
"""

from __future__ import annotations

import asyncio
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
    """Para worker (drain pendentes antes)."""
    global _WORKER_TASK
    if _WORKER_TASK is None:
        return
    queue = _ensure_queue()
    await queue.join()  # drena pendentes
    _WORKER_TASK.cancel()
    try:
        await _WORKER_TASK
    except asyncio.CancelledError:
        pass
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
            # Tenta encher batch com timeout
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
    """Continue batch via SQLAlchemy. Stub until PR 9 create table."""
    # TODO PR 9: implementar via pathrag.db.models.LLMAuditEventModel
    # session.bulk_insert_mappings(LLMAuditEventModel, [
    #     dataclasses.asdict(e) for e in batch
    # ])
    count = sum(1 for _ in batch)
    logger.debug("LLM audit batch persist (stub): %d events", count)

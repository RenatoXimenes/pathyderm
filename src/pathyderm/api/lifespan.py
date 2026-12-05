"""
FastAPI lifespan — startup/shutdown hooks.

CRITICAL: registers start_audit_worker on boot. Without this, audit events
they keep accumulating in memory (in-memory line) and never persist.

Uso em pathrag/api/main.py:
    from pathyderm.api.lifespan import lifespan
    app = FastAPI(lifespan=lifespan)
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from pathyderm.llm.audit import start_audit_worker, stop_audit_worker
from pathyderm.observability import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup: configura logging + inicia audit worker.
    Shutdown: drena audit worker."""
    # Boot
    configure_logging(level="INFO")
    logger.info("Pathyderm starting up...")

    await start_audit_worker()
    logger.info("LLM audit worker started")

    try:
        yield
    finally:
        # Shutdown
        logger.info("Pathyderm shutting down...")
        await stop_audit_worker()
        logger.info("LLM audit worker stopped")

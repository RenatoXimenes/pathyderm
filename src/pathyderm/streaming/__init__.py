"""Streaming layer — typed pipeline events + codecs (legacy/SSE).

Pipelines emitem `PipelineEvent` (frozen dataclasses, discriminated union).
API (chats/routes.py) layer uses `codecs` to serialize to the wire format
(NDJSON of the current frontend, or other futures).

NEVER let a pipeline emit direct string JSON. Pipeline issues Event;
serializer faz wire format.
"""

from .events import (
    CitationFix,
    CitationValidated,
    Error,
    Evidence,
    Final,
    PipelineEvent,
    RawEvent,
    Retrieved,
    Started,
    Status,
    Thinking,
    TokenDelta,
    ToolCallFinished,
    ToolCallStarted,
)

__all__ = [
    "CitationFix",
    "CitationValidated",
    "Error",
    "Evidence",
    "Final",
    "PipelineEvent",
    "RawEvent",
    "Retrieved",
    "Started",
    "Status",
    "Thinking",
    "TokenDelta",
    "ToolCallFinished",
    "ToolCallStarted",
]

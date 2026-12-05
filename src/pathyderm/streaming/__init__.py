"""Streaming layer — typed pipeline events + codecs (legacy/SSE).

Pipelines emit `PipelineEvent` (frozen dataclasses, discriminated union).
The API layer (chats/routes.py) uses `codecs` to serialize to the wire format
(NDJSON for the current frontend, or future others).

NEVER let a pipeline emit a JSON string directly. The pipeline emits an Event;
the serializer produces the wire format.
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

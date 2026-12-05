"""
Codecs: PipelineEvent ↔ wire format.

Stays compatible with the current frontend (NDJSON with the legacy schema) — no
new pipeline should serialize manually. Always `to_legacy_dict(event)` →
`to_ndjson_line(dict)` or `to_ndjson_line(event)` directly.

When we need another wire format (structured SSE, binary WebSocket,
etc), we add a function here — pipelines DO NOT change.

Inverse (`from_legacy_dict`) exists for `LegacyPipelineAdapter` to map events
from legacy to the new ones.
"""

from __future__ import annotations

import json
from typing import Any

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


# ---------------------------------------------------------------------------
# Event → legacy dict
# ---------------------------------------------------------------------------
def to_legacy_dict(event: PipelineEvent) -> dict[str, Any]:
    """Convert a typed event to the legacy dict {type: ..., ...} the frontend expects.

    Compatibility map (preserve exactly so as not to break the UI):
    - Thinking         → {"type": "thinking", "step": {...}}
    - Status           → {"type": "meta", "data": {...}}
    - Retrieved        → {"type": "context", "data": [...]}
    - TokenDelta       → {"type": "token", "content": "..."}  (reasoning=False)
                       → {"type": "reasoning", "content": "..."}  (reasoning=True)
    - Error            → {"type": "error", "message": "..."}
    - RawEvent         → payload as-is

    New events (Started/Evidence/ToolCall*/CitationValidated/Final) still
    have no legacy representation — the current frontend does not know them.
    They use `type: v2_<event_in_snake_case>` as a distinct prefix to avoid collisions.
    """
    if isinstance(event, Thinking):
        return {"type": "thinking", "step": event.step}

    if isinstance(event, Status):
        return {"type": "meta", "data": event.retrieval_info}

    if isinstance(event, Retrieved):
        return {"type": "context", "data": event.source_items}

    if isinstance(event, TokenDelta):
        wire_type = "reasoning" if event.reasoning else "token"
        return {"type": wire_type, "content": event.content}

    if isinstance(event, Error):
        # Legacy emits with `content` in stream.py:282; we preserve this for the
        # current UI and add a redundant `message` for new consumers.
        d: dict[str, Any] = {
            "type": "error",
            "content": event.message,
            "message": event.message,
        }
        if event.code:
            d["code"] = event.code
        if event.metadata:
            d["metadata"] = event.metadata
        return d

    if isinstance(event, CitationFix):
        d_cf: dict[str, Any] = {
            "type": "citation_fix",
            "fixed_text": event.fixed_text,
        }
        if event.diff:
            d_cf["diff"] = event.diff
        if event.metadata:
            d_cf["metadata"] = event.metadata
        return d_cf

    if isinstance(event, RawEvent):
        return dict(event.payload)

    # New events — no legacy representation. Prefix "v2_" so the UI knows
    # it is a new event (and ignores it until supported).
    if isinstance(event, Started):
        return {
            "type": "v2_started",
            "pipeline": event.pipeline_name,
            "trace_id": event.trace_id,
            "metadata": event.metadata,
        }
    if isinstance(event, Evidence):
        return {
            "type": "v2_evidence",
            "chunks": event.chunks,
            "rerank_method": event.rerank_method,
        }
    if isinstance(event, ToolCallStarted):
        return {
            "type": "v2_tool_call_started",
            "tool_name": event.tool_name,
            "tool_call_id": event.tool_call_id,
            "arguments": event.arguments,
        }
    if isinstance(event, ToolCallFinished):
        d2: dict[str, Any] = {
            "type": "v2_tool_call_finished",
            "tool_name": event.tool_name,
            "tool_call_id": event.tool_call_id,
            "result": event.result,
        }
        if event.error:
            d2["error"] = event.error
        return d2
    if isinstance(event, CitationValidated):
        return {
            "type": "v2_citation_validated",
            "valid_count": event.valid_count,
            "invalid_count": event.invalid_count,
            "issues": event.issues,
        }
    if isinstance(event, Final):
        d3: dict[str, Any] = {
            "type": "v2_final",
            "answer": event.answer,
            "citations": event.citations,
        }
        if event.usage is not None:
            d3["usage"] = event.usage
        if event.metadata:
            d3["metadata"] = event.metadata
        return d3

    raise TypeError(f"Unknown PipelineEvent variant: {type(event).__name__}")


# ---------------------------------------------------------------------------
# Event → NDJSON
# ---------------------------------------------------------------------------
def to_ndjson_line(event: PipelineEvent) -> str:
    """Serialize an event to 1 NDJSON line (UTF-8 preserved, trailing \\n).

    Same format as the `_as_event` legacy — does not break current frontend.
    """
    return json.dumps(to_legacy_dict(event), ensure_ascii=False) + "\n"


# ---------------------------------------------------------------------------
# Legacy dict → Event (used by LegacyPipelineAdapter)
# ---------------------------------------------------------------------------
def from_legacy_dict(payload: dict[str, Any]) -> PipelineEvent:
    """Inverse of `to_legacy_dict`: legacy dict → typed event.

    If `type` is unknown, it returns `RawEvent(payload)` (passthrough), which
    lets `LegacyPipelineAdapter` consume a legacy stream without
    losing data — future gaps show up as `RawEvent`, which we then map
    here.
    """
    t = payload.get("type")

    if t == "thinking":
        return Thinking(step=payload.get("step", {}))

    if t == "meta":
        return Status(retrieval_info=payload.get("data", {}))

    if t == "context":
        data = payload.get("data", [])
        if not isinstance(data, list):
            return RawEvent(payload=dict(payload))
        return Retrieved(source_items=data)

    if t == "token":
        return TokenDelta(content=payload.get("content", ""), reasoning=False)

    if t == "reasoning":
        return TokenDelta(content=payload.get("content", ""), reasoning=True)

    if t == "error":
        # Legacy emits `content`, new ones emit `message`. Accept both.
        msg = payload.get("message") or payload.get("content") or ""
        return Error(
            message=msg,
            code=payload.get("code"),
            metadata=payload.get("metadata", {}),
        )

    if t == "citation_fix":
        return CitationFix(
            fixed_text=payload.get("fixed_text")
            or payload.get("content")
            or payload.get("text")
            or "",
            diff=payload.get("diff", {}),
            metadata=payload.get("metadata", {}),
        )

    return RawEvent(payload=dict(payload))


def from_legacy_ndjson_line(line: str) -> PipelineEvent:
    """Parse 1 legacy NDJSON line and return a typed event."""
    payload = json.loads(line)
    if not isinstance(payload, dict):
        return RawEvent(payload={"raw": payload})
    return from_legacy_dict(payload)

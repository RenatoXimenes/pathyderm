"""
Typed pipeline events (Pathyderm v6 streaming contract).

Each `PipelineEvent` is a frozen dataclass. Pipelines emit
these types via `AsyncIterator[PipelineEvent]`. Serialization to the wire format
lives in `pathyderm.streaming.codecs`.

Legacy Inventory (preserved for current frontend compat):
- `thinking` → `Thinking(step=...)`
- `context`  → `Retrieved(source_items=...)`
- `meta`     → `Status(retrieval_info=...)`
- `token`    → `TokenDelta(content=..., reasoning=False)`
- `reasoning`→ `TokenDelta(content=..., reasoning=True)`
- `error`    → `Error(message=...)`

New events (not issued today, but reserved for pipelines v2):
- `Started` — pipeline started
- `Evidence` — final evidence pack assembled
- `ToolCallStarted`   — agent started a tool
- `ToolCallFinished`  — agent finished a tool
- `CitationValidated` — citation validator ran
- `Final`             — terminal answer with citations and usage

`RawEvent` is passthrough for legacy_adapter events that have not yet been
catalogued — avoids losing data during migration.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Union


@dataclass(frozen=True, slots=True)
class Started:
    """Pipeline started, useful for UI to show 'thinking...'."""

    pipeline_name: str
    trace_id: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Status:
    """Intermediate status (retrieval_info, phase, partial latency).

    Maps to the legacy `meta` event.
    """

    retrieval_info: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Thinking:
    """Observable reasoning step (UI shows it as a spinner with text).

    Maps to the legacy `thinking` event. `step` preserves current schema:
    {"id": str, "label": str, "status": "running"|"done"|"error", ...}
    """

    step: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Retrieved:
    """Retrieval results ready for UI.

    Maps to the legacy `context` event. `source_items` is the list of chunks
    with metadata (document_id, page, score, snippet) that the frontend renders
    on the feed panel.
    """

    source_items: list[dict[str, Any]]


@dataclass(frozen=True, slots=True)
class Evidence:
    """Final evidence pack assembled (chunks selected for synthesis).

    Pipelines v2 emit this for observability
    (which chunks were passed on to the LLM).
    """

    chunks: list[dict[str, Any]]
    rerank_method: str | None = None


@dataclass(frozen=True, slots=True)
class TokenDelta:
    """Streaming token delta.

    Maps to the legacy `token` (reasoning=False) and `reasoning` (reasoning=True).
    `reasoning=True` indicates <think>...</think> content from reasoning models
    (o1, qwen3, etc.) — UI renders separately.
    """

    content: str
    reasoning: bool = False


@dataclass(frozen=True, slots=True)
class ToolCallStarted:
    """Agent started running a tool."""

    tool_name: str
    tool_call_id: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ToolCallFinished:
    """Agent finished tool. `result` is serial-compatible."""

    tool_name: str
    tool_call_id: str
    result: Any
    error: str | None = None


@dataclass(frozen=True, slots=True)
class CitationValidated:
    """Citation validator ran. `valid_count`/`invalid_count` count citations."""

    valid_count: int
    invalid_count: int
    issues: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class CitationFix:
    """Pipeline corrected citations in the reply (replaces the displayed text).

    Maps to the legacy `citation_fix` event of `citefix_pipeline.py`. Contains the
    fixed text + optional diff. The frontend replaces the streamed text.
    """

    fixed_text: str
    diff: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Final:
    """Terminal event of success. Pipeline must not emit anything after.

    It does not exist in the legacy contract (which signals the end by just closing the HTTP stream).
    Pipelines v2 always emit this — makes tests/collection easier without inferring EOF.

    `answer` may be empty when `metadata["streamed"] is True` (the
    typical case of `LegacyPipelineAdapter` that streamed the content via TokenDelta).
    Consumers must treat `answer or "".join(token_deltas)` when it is streamed.
    """

    answer: str
    citations: list[dict[str, Any]] = field(default_factory=list)
    usage: dict[str, Any] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Error:
    """Terminal error event. Pipeline must not emit anything after."""

    message: str
    code: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class RawEvent:
    """Passthrough to unlisted legacy events.

    Used by `LegacyPipelineAdapter` when receiving a legacy event whose
    `type` does not match any of the above classes (avoids losing
    data during migration); when a new type appears here, we create the
    typed class and map it in the codec.
    """

    payload: dict[str, Any]


PipelineEvent = Union[  # noqa: UP007 - runtime typing.Union alias
    Started,
    Status,
    Thinking,
    Retrieved,
    Evidence,
    TokenDelta,
    ToolCallStarted,
    ToolCallFinished,
    CitationValidated,
    CitationFix,
    Final,
    Error,
    RawEvent,
]
"""Discriminated union of all events that pipelines can emit."""

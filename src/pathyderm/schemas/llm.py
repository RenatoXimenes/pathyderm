"""
Contracts for LLM calls.

Every LLM call in Pathyderm goes through `pathrag.llm.dispatcher.dispatch()`,
which receives `LLMRequest` and returns `LLMResponse`. Each call emits one
`LLMAuditEvent` (recorded in `llm_audit_events` via Alembic).

Absolute rules:
- `Decimal` for `cost_usd` (NEVER float).
- Streaming audited on `finally` (cover partial falls → status="partial").
- Audit sink fail DO NOT drop LLM call.
- Raw Prompt NEVER recorded by default (only `prompt_hash`).
- `trace_id` comes from the request context, NEVER invented by the provider.
- Provider NEVER decides fallback. Fallback is explicit policy above
  Dispatcher and appears as NOVA call on audit.
- Nested call tool: new call with `parent_trace_id` from the originator call.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Literal


class MessageRole(str, Enum):  # noqa: UP042 - str(Enum) formatting differs from StrEnum
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


@dataclass(frozen=True)
class Message:
    """Message in OpenAI-like format (compat with tool calls)."""

    role: MessageRole
    content: str
    name: str | None = None
    tool_call_id: str | None = None


LLMStatus = Literal["ok", "partial", "error", "cancelled"]


@dataclass(frozen=True)
class LLMRequest:
    """Standard request for any LLM call in Pathyderm.

    Attributes:
        role: call semantic paper (e.g. "synthesis", "rerank_judge",
            "agent_planner", "keyword_extraction"). Define which setting key solves the model.
        setting_used: Settings key that has been consulted to resolve the template
            (e.g. "synthesis_model"). Allows to audit which config fired the call.
        messages: List of messages in OpenAI-like format.
        model_override: Force a specific model by ignoring setting_used. Use
            only in tests or in administrative flows. Always audited.
        temperature: optional; default read from registry.
        max_tokens: optional; default read from registry.
        trace_id: "father" request ID (comes from FastAPI middleware). Required
            in production; optional only for CLI/scripts.
        parent_trace_id: used when this call is nested (LLM inside tool).
        methadata: extra observability (request_id, user_id, document_id, etc.)
    """

    role: str
    setting_used: str
    messages: list[Message]
    model_override: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None
    trace_id: str | None = None
    parent_trace_id: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResponse:
    """Standard response from any provider."""

    text: str
    provider: str
    model: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    cost_usd: Decimal | None
    finish_reason: str | None
    raw_id: str | None
    # Tool calls returned by model (if any)
    tool_calls: list[dict] = field(default_factory=list)


@dataclass(frozen=True)
class LLMAuditEvent:
    """Audit event persisted in the `llm_audit_events` table.

    Status:
        - "ok":         call completed with finish_reason=stop|length
        - "partial": streaming delivered content but connection crashed
        - "error":      error in the call (provider HTTP error, JSON parse, etc.)
        - "cancelled": request cancelled by client (HTTP disconnect, ctrl-C)
    """

    role: str
    setting_used: str
    provider: str
    model: str
    prompt_hash: str
    input_tokens: int | None
    output_tokens: int | None  # partial if status == "partial"
    latency_ms: int
    cost_usd: Decimal | None
    trace_id: str
    parent_trace_id: str | None
    status: LLMStatus
    error_type: str | None = None
    error_message: str | None = None
    metadata: dict[str, str] = field(default_factory=dict)

"""PipelineRequest — full input of a user query.

Immutable. Contains EVERYTHING the pipeline needs to answer:
- query + history (essential)
- thread/user/folder ids (scope)
- config overrides (model_override, top_k, etc. — overwrite PipelineConfig)
- selected_documents (restrict search to specific docs)
- mode (which pipeline has been chosen)

DO NOT contain:
- DB session, dispatcher, audit, cancellation → goes in PipelineContext
- static knobs (default models, budgets) → goes on PipelineConfig
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class PipelineRequest:
    """Immutable input of a user query.

    Attributes:
        query: current user question
        history: list [{role, content}] of previous turns
        thread_id: thread/conversation ID
        user_id: User ID (multitenant)
        folder_id: optional filter by document folder
        selected_document_ids: optional filter by specific docs
        mode: which pipeline to run (resolve via PipelineMode)
        request_id: Single request ID (come from FastAPI middleware)
        overrides: request-specific knobs (model_override,
                   top_k_override, system_prompt_override, etc).
                   Override PipelineConfig at runtime.
    """

    query: str
    history: list[dict[str, str]] = field(default_factory=list)
    thread_id: str | None = None
    user_id: str | None = None
    folder_id: str | None = None
    selected_document_ids: list[str] = field(default_factory=list)
    mode: str = "auto"
    request_id: str | None = None
    overrides: dict[str, Any] = field(default_factory=dict)

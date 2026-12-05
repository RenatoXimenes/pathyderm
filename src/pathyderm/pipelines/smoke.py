"""
SmokePipeline — deterministic pipeline for smoke tests end-to-end.

DOES NOT call the LLM, DOES NOT touch the DB, DOES NOT retrieve. Only emits a fixed
sequence of events to validate that the WIRING of API → registry → pipeline
→ stream → wire format works end-to-end.

Typical use:
- Chats/routes.py integration test without relying on credentials/DB
- Quick check on deploy: curl with mode=smoke should return
  known NDJSON
- Front-end debugging (consume synthetic events)

Events issued (always in the same order):
1. Started(pipeline_name="smoke")
2. Thinking(step={...status: in_progress})
3. Status(retrieval_info={mode: "smoke"})
4. Retrieved(source_items=[{...synthetic...}])
5. Thinking(step={...status: done})
6. TokenDelta x N (configurable via request.overrides["smoke_tokens"])
7. CitationValidated(valid_count=1, invalid_count=0)
8. Final(answer=...)

Honors cancellation: checks context.cancelled() between tokens.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from pathyderm.streaming.events import (
    CitationValidated,
    Error,
    Final,
    PipelineEvent,
    Retrieved,
    Started,
    Status,
    Thinking,
    TokenDelta,
)

from . import errors as err_codes
from .config import PipelineConfig
from .context import PipelineContext
from .registry import register_pipeline
from .request import PipelineRequest

MODE_SMOKE = "smoke"
"""Mode string for SmokePipeline. Not among the canonical registry.MODE_* because
it is not a real retrieval technology — it is a test fixture."""


_DEFAULT_TOKENS = ("Hello, ", "this ", "is ", "a ", "smoke ", "test ", "response.")
"""Default token sequence if the request does not set overrides['smoke_tokens']."""


class SmokePipeline:
    """Deterministic pipeline for smoke tests."""

    name: str = MODE_SMOKE

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        # --- Lifecycle: Started ---
        yield Started(
            pipeline_name=self.name,
            trace_id=context.trace_id,
            metadata={
                "request_id": request.request_id or "",
                "smoke": True,
            },
        )

        # --- Thinking start ---
        yield Thinking(
            step={
                "id": "smoke_intent",
                "type": "reasoning",
                "title": "Smoke pipeline running",
                "status": "in_progress",
                "items": ["Deterministic pipeline — no LLM call"],
            }
        )

        # --- Status / meta ---
        yield Status(
            retrieval_info={
                "mode": "smoke",
                "user_query": request.query,
                "history_messages_count": len(request.history),
            }
        )

        # --- Retrieved (synthetic source items) ---
        yield Retrieved(
            source_items=[
                {
                    "document_id": "smoke-doc-1",
                    "filename": "smoke-fixture.txt",
                    "page_number": 1,
                    "start_line": 1,
                    "end_line": 3,
                    "content": "Synthetic excerpt from the smoke pipeline.",
                    "score": 1.0,
                }
            ]
        )

        # --- Thinking done ---
        yield Thinking(
            step={
                "id": "smoke_intent",
                "type": "reasoning",
                "title": "Smoke pipeline running",
                "status": "completed",
                "items": ["Deterministic pipeline — no LLM call"],
            }
        )

        # --- TokenDelta sequence (cancelable) ---
        tokens = self._resolve_tokens(request)
        token_delay_s = self._resolve_token_delay(request)

        full_answer_parts: list[str] = []
        for token in tokens:
            if context.cancelled():
                yield Error(
                    message="cancelled during smoke token stream",
                    code=err_codes.CANCELLED,
                )
                return
            if token_delay_s > 0:
                await asyncio.sleep(token_delay_s)
            yield TokenDelta(content=token)
            full_answer_parts.append(token)

        full_answer = "".join(full_answer_parts)

        # --- CitationValidated (semantic validator passed) ---
        yield CitationValidated(
            valid_count=1,
            invalid_count=0,
            issues=[],
        )

        # --- Final ---
        yield Final(
            answer=full_answer,
            citations=[
                {
                    "label": "[E0]",
                    "source_span": {
                        "chunk_id": "smoke-chunk-1",
                        "document_id": "smoke-doc-1",
                        "page_number": 1,
                    },
                    "confidence": 1.0,
                }
            ],
            usage={"total_tokens": len(tokens), "cost_usd": "0"},
            metadata={"adapter": "smoke", "deterministic": True},
        )

    # -----------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------
    def _resolve_tokens(self, request: PipelineRequest) -> tuple[str, ...]:
        """Allows override via request.overrides['smoke_tokens'] (list)."""
        override = (request.overrides or {}).get("smoke_tokens")
        if isinstance(override, (list, tuple)) and all(isinstance(t, str) for t in override):
            return tuple(override)
        return _DEFAULT_TOKENS

    def _resolve_token_delay(self, request: PipelineRequest) -> float:
        """Allows override via request.overrides['smoke_token_delay_s'] (float)."""
        override = (request.overrides or {}).get("smoke_token_delay_s", 0.0)
        try:
            return max(0.0, float(override))
        except (TypeError, ValueError):
            return 0.0


# Auto-register at import time
register_pipeline(MODE_SMOKE, SmokePipeline())

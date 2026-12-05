# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
"""LegacyPipelineAdapter — wraps kg_query_stream legacy in the new contract.

Why it exists: the current system runs 100% via `pathyderm.engine.query.
stream::kg_query_stream`. Call the registered adapter with `pipelines.get(mode).run(...)`
without first having the legacy in this contract would mean:
1. Break everything during migration, OR
2. Maintain double path on API (bad smell).

Solution: This adapter exposes `kg_query_stream` as a regular `Pipeline`.
API starts calling via registry since day 0 (mode='legacy' default).
Each new pipeline (naive_v2, pathrag_v2, etc.) enters as another mode in
registration, no change in API.

It DOES NOT modify `kg_query_stream`. Only consumes its NDJSON stream and converts
as a typed event using `from_legacy_dict`.

Since the legacy emits NDJSON STRINGS (not dicts), the adapter needs to parse
back. Wasteful but correct — phase 1 will eliminate it.

API currently builds `global_config` and `QueryParam` with many fields
(user_settings, addon_params, llm_kwargs, document_ids, top_k, budgets).
Rebuilding this here would be doubling fragile logic. Instead, the adapter
receives **`LegacyResources`** via `context.resources["legacy"]` — the API builds it,
the adapter only passes it on to `kg_query_stream`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from pathyderm.streaming.codecs import from_legacy_dict
from pathyderm.streaming.events import (
    Error,
    Final,
    PipelineEvent,
    Started,
)

from . import errors as err_codes
from .config import PipelineConfig
from .context import PipelineContext
from .registry import MODE_LEGACY, register_pipeline
from .request import PipelineRequest

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# LegacyResources — typed bridge to kg_query_stream
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class LegacyResources:
    """Pre-built resources to feed the legacy `kg_query_stream`.

    API builds this dataclass (from `rag` LightRAG instance +
    `user_settings` + `chat` config) and inject into `context.resources["legacy"]`
    Before you call `pipeline.run(...)`.

    Attributes:
        rag: LightRAG instance (already bootstrapped). Used to extract
            knowledge_graph_inst, entities_vdb, llm_response_cache, etc.
        global_config: complete dict already populated by API (system_prompts,
            llm_model_func, addon_params, keyword_extraction_*, api_keys,
            agent_max_iterations, retrieval_top_k, max_token_for_text_unit,
            etc). Adapter goes straight to the stream.
        query_param_kwargs: `QueryParam` kwargs (mode, top_k, document_ids,
            max_token_for_*). Adapter injects `history_messages` on top and
            instantiates QueryParam.
    """

    rag: Any
    global_config: dict[str, Any]
    query_param_kwargs: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Adapter
# ---------------------------------------------------------------------------
class LegacyPipelineAdapter:
    """Wrap `kg_query_stream` in the `Pipeline` contract.

    `LegacyResources` resolution order:
    1. `context.resources["legacy"]` (official path — API injects it)
    2. `rag_resolver` callable injected into the builder (test path / back-compat)

    Both are optional; if none resolves, it emits `Error(code=err_codes.CONFIG_ERROR)`.
    """

    name: str = "legacy"

    def __init__(self, rag_resolver: Callable[[], Any] | None = None) -> None:
        """rag_resolver: optional. Receives nothing and returns `rag` (LightRAG).
        Maintained ONLY for retrocompat with tests — in prod, always pass
        via `context.resources["legacy"]`.
        """
        self._rag_resolver = rag_resolver

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        """Delegates to legacy kg_query_stream. Maps events back to typed events.

        Flow:
        1. Emits `Started`
        2. Resolve `LegacyResources` (resources['legacy'] → rag_resolver)
        3. Call kg_query_stream(...) — it emits NDJSON strings
        4. For each string: parse JSON → from_legacy_dict → yield event typed
        5. End of stream: issues `Final(metadata.streamed=True)` (tokens already
           were issued via TokenDelta sequence)
        6. Exception: issues `Error(code=err_codes.LEGACY_EXCEPTION)` and returns

        Cancellation: checks `context.cancelled()` between events. If set,
        issues `Error(code=err_codes.CANCELLED)` and returns. Can't stop
        the legacy inside (legacy does not know cancel) — just stop consuming
        the stream (asyncio garbage collects the async generator).
        """
        yield Started(
            pipeline_name=self.name,
            trace_id=context.trace_id,
            metadata={"mode": request.mode, "request_id": request.request_id or ""},
        )

        try:
            resources = self._resolve_legacy_resources(context)
            if resources is None:
                yield Error(
                    message=(
                        "LegacyPipelineAdapter: missing context.resources['legacy'] "
                        "(LegacyResources) or rag_resolver. The API must inject it "
                        "before calling pipeline.run()."
                    ),
                    code=err_codes.CONFIG_ERROR,
                )
                return

            # Lazy import — avoids loading legacy stream out of request scope
            from pathyderm.streaming.stream import kg_query_stream

            stream_kwargs = self._build_stream_kwargs(resources, request)

            async for raw in kg_query_stream(
                query=request.query,
                **stream_kwargs,
                global_config=resources.global_config,
            ):
                if context.cancelled():
                    yield Error(message="cancelled", code=err_codes.CANCELLED)
                    return

                event = self._parse_legacy_chunk(raw)
                if event is None:
                    continue
                yield event

        except Exception as exc:
            logger.exception("LegacyPipelineAdapter.run: unexpected exception")
            yield Error(message=str(exc), code=err_codes.LEGACY_EXCEPTION)
            return

        yield Final(
            answer="",  # already issued via TokenDelta sequence
            citations=[],
            usage=None,
            metadata={"adapter": "legacy", "streamed": True},
        )

    # -----------------------------------------------------------------
    # Resolution helpers
    # -----------------------------------------------------------------
    def _resolve_legacy_resources(self, context: PipelineContext) -> LegacyResources | None:
        """Try resources['legacy'] first, fallback to rag_resolver."""
        legacy = context.resources.get("legacy")
        if isinstance(legacy, LegacyResources):
            return legacy

        # Backward-compat: rag_resolver injected in tests
        if self._rag_resolver is not None:
            rag = self._rag_resolver()
            if rag is not None:
                # Rebuild minimal global_config from rag (for tests only)
                return LegacyResources(
                    rag=rag,
                    global_config=dict(getattr(rag, "global_config", {}) or {}),
                    query_param_kwargs={},
                )

        return None

    def _build_stream_kwargs(
        self,
        resources: LegacyResources,
        request: PipelineRequest,
    ) -> dict[str, Any]:
        """Mounts kwargs of `kg_query_stream` (except query/global_config).

        Components that kg_query_stream explicitly expect come from
        `resources.rag` (LightRAG instance). `query_param` is built to
        from `resources.query_param_kwargs` + `history_messages` of
        request. Keep exact shape of what `chats/routes.py:853-864` goes through.
        """
        from pathyderm.lib.base import QueryParam

        rag = resources.rag

        # Mount QueryParam: API kwargs + history_messages of request +
        # stream=True (always — adapter only runs in streaming mode).
        qp_kwargs = dict(resources.query_param_kwargs)
        qp_kwargs.setdefault("mode", "hybrid")
        qp_kwargs["history_messages"] = request.history
        qp_kwargs["stream"] = True
        query_param = QueryParam(**qp_kwargs)

        # Mirror exactly what chats/routes.py is going through today
        return {
            "knowledge_graph_inst": rag.chunk_entity_relation_graph,
            "entities_vdb": rag.entities_vdb,
            "relationships_vdb": rag.relationships_vdb,
            "text_chunks_db": rag.text_chunks,
            "query_param": query_param,
            "hashing_kv": getattr(rag, "llm_response_cache", None),
            "full_docs_db": getattr(rag, "full_docs", None),
            "chunks_vdb": getattr(rag, "chunks_vdb", None),
        }

    def _parse_legacy_chunk(self, raw: str | bytes | dict) -> PipelineEvent | None:
        """Parses 1 chunk of the legacy stream into a PipelineEvent.

        Accept string (NDJSON line), bytes or dict. Returns `None` for
        empty/invalid chunks.
        """
        if not raw:
            return None

        if isinstance(raw, dict):
            return from_legacy_dict(raw)

        if isinstance(raw, bytes):
            raw = raw.decode("utf-8", errors="replace")

        line = raw.rstrip("\n").strip()
        if not line:
            return None

        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            logger.warning("LegacyPipelineAdapter: NDJSON parse error: %r", line[:200])
            return None

        if not isinstance(payload, dict):
            return None

        return from_legacy_dict(payload)


# -----------------------------------------------------------------
# Auto-register at import time
# -----------------------------------------------------------------
register_pipeline(MODE_LEGACY, LegacyPipelineAdapter())

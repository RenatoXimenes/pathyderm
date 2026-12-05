# Adapted from BUPT-GAMMA/PathRAG (MIT License).
# See THIRD_PARTY_NOTICES.md for the upstream copyright and permission notice.
"""
NaiveRagPipeline — RAG simple vector (no KG, no agent, no rerank).

Simplest pipeline possible to demonstrate Pipeline end-to-end contract:
1. Recupera top-K chunks via retriever injetado
2. Synthesize the answer with `pathyderm.generation.synthesis.synthesize_answer`
   (which internally passes through `pathyderm.llm.dispatch`)
3. Issue events in sequence according to contract

DO NOT rerank, query decomposition, agent, semantic validation
Cost-effective, etc. Use PathRagPipeline or ExtractivePipeline for this.

## Retriever injection

The pipeline does not know details of vector_search/BM25/etc. Receives a
`Retriever` callable via `context.resources["retriever"]`:

```python
async def my_retriever(query: str, top_k: int) -> list[RetrievedChunk]:
    ...

context.resources["retriever"] = my_retriever
```

Reasons:
- Testability (mock retriever without DB)
- Decoupling do storage backend (vector_search atual vs futuro)
- Can plug reranker between retriever and synthesis without changing pipeline

In production, API builds the retriever from the `rag` LightRAG instance
and inject. Pattern mirror LegacyResources of `legacy_adapter.py`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Protocol

from pathyderm.schemas.chunk import RetrievedChunk
from pathyderm.streaming.events import (
    CitationValidated,
    Error,
    Evidence,
    Final,
    PipelineEvent,
    Retrieved,
    Started,
    Thinking,
)

from . import errors as err_codes
from .config import PipelineConfig
from .context import PipelineContext
from .registry import MODE_NAIVE_RAG, register_pipeline
from .request import PipelineRequest


# ---------------------------------------------------------------------------
# Retriever protocol — whoever injects must comply with this interface
# ---------------------------------------------------------------------------
class Retriever(Protocol):
    """Callable async (query, top_k) -> list[RetrievedChunk]."""

    async def __call__(
        self, query: str, top_k: int
    ) -> list[RetrievedChunk]: ...  # pragma: no cover


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------
class NaiveRagPipeline:
    """RAG minimum vector, no KG, no rerank, no agent.

    Fluxo:
        Started → Thinking(retrieve) → Retrieved → Thinking(synth) →
        Evidence → Final (or Error at any point)
    """

    name: str = MODE_NAIVE_RAG

    async def run(
        self,
        request: PipelineRequest,
        config: PipelineConfig,
        context: PipelineContext,
    ) -> AsyncIterator[PipelineEvent]:
        yield Started(
            pipeline_name=self.name,
            trace_id=context.trace_id,
            metadata={"mode": request.mode, "request_id": request.request_id or ""},
        )

        retriever = self._resolve_retriever(context)
        if retriever is None:
            yield Error(
                message=(
                    "NaiveRagPipeline: contexto sem retriever. Inject via "
                    "context.resources['retriever'] = async (query, top_k) -> "
                    "list[RetrievedChunk]."
                ),
                code=err_codes.CONFIG_MISSING_RESOURCE,
            )
            return

        # ───────── Retrieval ─────────
        yield Thinking(
            step={
                "id": "naive_retrieve",
                "type": "reasoning",
                "title": "Recuperando documentos",
                "status": "in_progress",
                "items": [f"top_k={config.top_k_retrieve}"],
            }
        )

        if context.cancelled():
            yield Error(message="cancelled", code=err_codes.CANCELLED)
            return

        try:
            chunks = await retriever(request.query, config.top_k_retrieve)
        except Exception as exc:
            context.logger.exception("NaiveRagPipeline: retriever failed")
            yield Error(message=f"retriever failed: {exc}", code=err_codes.PROVIDER_ERROR)
            return

        if not chunks:
            yield Error(
                message="Nenhum chunk relevante encontrado pra responder a query.",
                code=err_codes.VALIDATION_NO_EVIDENCE,
            )
            return

        yield Retrieved(source_items=[_chunk_to_source_item(c) for c in chunks])
        yield Thinking(
            step={
                "id": "naive_retrieve",
                "type": "reasoning",
                "title": "Recuperando documentos",
                "status": "completed",
                "items": [f"{len(chunks)} chunks"],
            }
        )

        # ───────── Synthesis ─────────
        synthesis_chunks = chunks[: config.top_k_synthesis]
        yield Evidence(
            chunks=[_chunk_to_dict(c) for c in synthesis_chunks],
            rerank_method=None,  # naive: no rerank
        )

        yield Thinking(
            step={
                "id": "naive_synth",
                "type": "reasoning",
                "title": "Sintetizando resposta",
                "status": "in_progress",
                "items": [f"{len(synthesis_chunks)} chunks no evidence pack"],
            }
        )

        if context.cancelled():
            yield Error(message="cancelled", code=err_codes.CANCELLED)
            return

        try:
            from pathyderm.generation.synthesis import synthesize_answer
        except ImportError as exc:
            yield Error(
                message=f"synthesis module missing: {exc}",
                code=err_codes.CONFIG_ERROR,
            )
            return

        try:
            answer = await synthesize_answer(
                question=request.query,
                chunks=synthesis_chunks,
                trace_id=context.trace_id,
                validate_after=config.enable_citation_validator,
            )
        except Exception as exc:
            context.logger.exception("NaiveRagPipeline: synthesize_answer failed")
            yield Error(
                message=f"synthesis failed: {exc}",
                code=err_codes.PROVIDER_ERROR,
            )
            return

        yield Thinking(
            step={
                "id": "naive_synth",
                "type": "reasoning",
                "title": "Sintetizando resposta",
                "status": "completed",
                "items": [
                    f"{len(answer.text)} chars",
                    f"{len(answer.citations)} citations",
                    f"abstained={answer.abstained}",
                ],
            }
        )

        # Citation validation has already been done within synthesize_answer.
        # We've issued derived summary for UI.
        if config.enable_citation_validator and answer.citations is not None:
            yield CitationValidated(
                valid_count=len(answer.citations),
                invalid_count=0,  # synthesize_answer only preserves valid
                issues=[],
            )

        yield Final(
            answer=answer.text,
            citations=[_citation_to_dict(c) for c in answer.citations],
            usage=answer.metadata,
            metadata={
                "pipeline": self.name,
                "abstained": answer.abstained,
                "confidence": answer.confidence,
            },
        )

    # -----------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------
    def _resolve_retriever(self, context: PipelineContext) -> Retriever | None:
        """Retriever search in context.resources['retriever']."""
        retriever = context.resources.get("retriever")
        if callable(retriever):
            return retriever  # type: ignore[return-value]
        return None


# ---------------------------------------------------------------------------
# Serialization Helpers
# ---------------------------------------------------------------------------
def _chunk_to_source_item(chunk: RetrievedChunk) -> dict:
    """Convert RetrievedChunk to `Retrieved` event (IU sidebar) dict."""
    return {
        "document_id": chunk.document_id,
        "chunk_id": chunk.chunk_id,
        "page_number": chunk.page_number,
        "content": chunk.text[:500] + ("..." if len(chunk.text) > 500 else ""),
        "score": chunk.score,
        "source": chunk.source,
        "rank": chunk.rank,
    }


def _chunk_to_dict(chunk: RetrievedChunk) -> dict:
    """Full chunk serialization for Evidence event."""
    return {
        "document_id": chunk.document_id,
        "chunk_id": chunk.chunk_id,
        "text": chunk.text,
        "score": chunk.score,
        "source": chunk.source,
        "rank": chunk.rank,
        "page_number": chunk.page_number,
        "section_path": list(chunk.section_path),
    }


def _citation_to_dict(citation) -> dict:
    """Serializes Citation for Final Event dict.

    Citation is dataclass — use dataclasses.asdict but with treatment
    for a nested source_span.
    """
    from dataclasses import asdict

    try:
        return asdict(citation)
    except TypeError:
        # Fallback if already dict
        return citation if isinstance(citation, dict) else {"label": str(citation)}


# ---------------------------------------------------------------------------
# Auto-register at import time
# ---------------------------------------------------------------------------
register_pipeline(MODE_NAIVE_RAG, NaiveRagPipeline())

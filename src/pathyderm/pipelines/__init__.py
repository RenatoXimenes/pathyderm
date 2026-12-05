"""Pipelines layer — pipeline orchestration por tecnologia.

Every technology (PathRAG, NaiveRAG, Agent, ProofRAG) has its file here,
implementing `Pipeline` protocol. API (chats/routes.py) calls via
`registry.get(mode).run(request, context)`.

Estrutura:
- protocol.py    → Pipeline ABC
- request.py     → PipelineRequest
- context.py     → PipelineContext
- config.py      → PipelineConfig
- registry.py    → get_pipeline(mode)
- legacy_adapter.py → wraps kg_query_stream legacy in new contract

Real Pipelines (naive_rag.py, pathrag.py, agent.py, proofrag.py) will come in
later phases (each after validation).
"""

# Auto-register pipelines in the import package. New pipelines (pathrag,
# Agent, proofrag) will also be imported here as soon as they exist.
from . import (
    legacy_adapter,  # noqa: F401  (side-effect: register MODE_LEGACY)
    naive_rag,  # noqa: F401  (side-effect: register MODE_NAIVE_RAG)
    smoke,  # noqa: F401  (side-effect: register "smoke")
)
from .config import PipelineConfig
from .context import PipelineContext
from .middleware import MetricsMiddleware, TimeoutMiddleware, with_middleware
from .protocol import Pipeline, collect_pipeline, collect_pipeline_result
from .registry import (
    PipelineMode,
    get_pipeline,
    list_pipelines,
    register_pipeline,
)
from .request import PipelineRequest
from .result import PipelineResult
from .router import is_known_mode, resolve_mode

__all__ = [
    "MetricsMiddleware",
    "Pipeline",
    "PipelineConfig",
    "PipelineContext",
    "PipelineMode",
    "PipelineRequest",
    "PipelineResult",
    "TimeoutMiddleware",
    "collect_pipeline",
    "collect_pipeline_result",
    "get_pipeline",
    "is_known_mode",
    "list_pipelines",
    "register_pipeline",
    "resolve_mode",
    "with_middleware",
]

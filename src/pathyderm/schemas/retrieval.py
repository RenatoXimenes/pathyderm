"""RetrievalResult — consolidated output of the retrieval pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from pathyderm.schemas.chunk import RetrievedChunk


class RetrievalSource(str, Enum):  # noqa: UP042 - str(Enum) formatting differs from StrEnum
    VECTOR = "vector"
    GRAPH_LOCAL = "graph_local"
    GRAPH_GLOBAL = "graph_global"
    LEXICAL_BM25 = "lexical_bm25"
    RERANK = "rerank"


@dataclass(frozen=True)
class RetrievalResult:
    """Consolidated output of the retrieval pipeline (after fusion + rerank).

    Attributes:
        Chunks: top-K final chunks (scor-ordered).
        sources_used: what sources contributed (auditory).
        latency_ms_per_source: time from each source (debug/perf).
        rerank_applied: went through rerank LLM/cross-encoder.
        total_candidates: Total unique Chunks before the top-K.
        trace_id: rastreabilidade.
    """

    chunks: list[RetrievedChunk]
    sources_used: list[RetrievalSource]
    latency_ms_per_source: dict[str, int] = field(default_factory=dict)
    rerank_applied: bool = False
    total_candidates: int = 0
    trace_id: str | None = None

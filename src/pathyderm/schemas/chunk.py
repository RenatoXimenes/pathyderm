"""Chunks — Fundamental Retrieval Unit.

Three variants represent life cycle stages:
- RawChunk: parser output (text + basic metadata)
- IndexedChunk: recorded on vector store (with embedding)
- RetrievedChunk: coming from the retrieval (with score + source)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


@dataclass(frozen=True)
class RawChunk:
    """Freshly extracted Chunk from the parser."""

    text: str
    document_id: str
    chunk_id: str  # deterministic (e.g. content hash + position)
    section_path: list[str] = field(default_factory=list)
    page_number: int | None = None
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class IndexedChunk:
    """Chunk recorded in the vector store. It has embedding."""

    text: str
    document_id: str
    chunk_id: str
    embedding: list[float]
    section_path: list[str] = field(default_factory=list)
    page_number: int | None = None
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class RetrievedChunk:
    """Chunk's coming from a search."""

    text: str
    document_id: str
    chunk_id: str
    score: float  # normalizado 0..1
    source: Literal["vector", "graph_local", "graph_global", "lexical_bm25", "rerank"]
    rank: int  # position in source list
    section_path: list[str] = field(default_factory=list)
    page_number: int | None = None
    metadata: dict[str, str] = field(default_factory=dict)

"""
Pathyderm — schemas
====================

Shared contracts that cross boundaries between modules.

GRADE: This package does NOT matter from any other package of the project.
Internal types to a module stay in the module itself.
"""

from pathyderm.schemas.chunk import IndexedChunk, RawChunk, RetrievedChunk
from pathyderm.schemas.citation import Citation, SourceSpan
from pathyderm.schemas.generation import GeneratedAnswer
from pathyderm.schemas.llm import (
    LLMAuditEvent,
    LLMRequest,
    LLMResponse,
    LLMStatus,
    Message,
    MessageRole,
)
from pathyderm.schemas.retrieval import RetrievalResult, RetrievalSource

__all__ = [
    # chunk
    "RawChunk",
    "IndexedChunk",
    "RetrievedChunk",
    # citation
    "Citation",
    "SourceSpan",
    # generation
    "GeneratedAnswer",
    # llm
    "LLMRequest",
    "LLMResponse",
    "LLMAuditEvent",
    "LLMStatus",
    "Message",
    "MessageRole",
    # retrieval
    "RetrievalResult",
    "RetrievalSource",
]

"""PipelineConfig — static knobs resolved at request start.

Immutable. Contains ALREADY RESOLVED setup (settings + user prefs + admin).
The pipeline reads from here without going back to the DB.

DO NOT contain:
- query/history → PipelineRequest
- DB session, dispatcher, etc → PipelineContext

The resolution (DB + settings + overrides) takes place in a builder function in the
API/middleware layer, BEFORE the pipeline runs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class PipelineConfig:
    """Pipeline static knobs (already resolved via settings + user prefs).

    Attributes:
        synthesis_model: provider:model for synthesis (override settings)
        keyword_extraction_model: model override for keyword extraction
        query_rewrite_model: model override for query rewriting
        rerank_model: reranker model (cross-encoder or LLM judge)
        top_k_retrieve: raw retrieval candidates
        top_k_rerank: top-N after rerank
        top_k_synthesis: final chunks passed for synthesizer
        max_tokens_answer: output budget for synthesis
        enable_citation_validator: runs the semantic validator (expensive)
        enable_critic: runs the L4 actor-critic
        max_agent_iterations: iteration limit for the agent loop
        language: output language (defaults to English)
        temperature: default temperature of synthesis
        extra: bag for knobs not yet typed (use sparingly).
    """

    synthesis_model: str | None = None
    keyword_extraction_model: str | None = None
    query_rewrite_model: str | None = None
    rerank_model: str | None = None

    top_k_retrieve: int = 50
    top_k_rerank: int = 10
    top_k_synthesis: int = 5
    max_tokens_answer: int = 1024

    enable_citation_validator: bool = True
    enable_critic: bool = False
    max_agent_iterations: int = 5

    language: str = "en"
    temperature: float = 0.0

    extra: dict[str, Any] = field(default_factory=dict)

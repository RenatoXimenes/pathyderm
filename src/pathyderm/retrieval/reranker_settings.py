"""
Resolve cross-encoder settings explicitly.

Absolute traceability: all decisions come from user_settings.advanced_config.
No hidden default. Each call site logs the resolved state.

Flags per point of application (all opt-in, default False):
  - cross_encoder_model: str | None selects the Hugging Face model. None
    disables cross-encoder reranking regardless of the toggles below.
  - rerank_entity_seeds: bool → reranks entity candidates before depth-first search.
  - rerank_fact_triples: bool → reranks fact triples before formatting the factoid answer.
"""

from typing import Any


def resolve_cross_encoder_model(user_settings: Any) -> str | None:
    """Returns model_name configured by the user, or None if not configured.

    None disables cross-encoder reranking at every call site.
    Call sites skip the rerank and log the decision.
    """
    if user_settings is None:
        return None
    advanced = getattr(user_settings, "advanced_config", None)
    if not isinstance(advanced, dict):
        return None
    value = advanced.get("cross_encoder_model")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _resolve_bool(user_settings: Any, key: str) -> bool:
    """Read advanced_config bool. None/ausente → False. Private Helper."""
    if user_settings is None:
        return False
    advanced = getattr(user_settings, "advanced_config", None)
    if not isinstance(advanced, dict):
        return False
    return bool(advanced.get(key, False))


def resolve_rerank_entity_seeds(user_settings: Any) -> bool:
    """Apply cross-encoder to select top-K seed entities before
    DFS (upstream fix). It only has effect if cross_encoder_model is set.
    """
    return _resolve_bool(user_settings, "rerank_entity_seeds")


def resolve_rerank_fact_triples(user_settings: Any) -> bool:
    """Cross-encode the fact-triples returned by search_fact_triples
    before pathrag_search format the factoroid answer. It only has effect if
    cross_encoder_model is set E fact_triples_enabled=True on folder/user.
    """
    return _resolve_bool(user_settings, "rerank_fact_triples")


# ──────────────────────────────────────────────────────────────────────
# Reranker API (cloud) — separate from the local EC
# focused_qa_engine as a primary reranker (low latency via API).
# ──────────────────────────────────────────────────────────────────────
DEFAULT_API_RERANKER_MODEL = "Qwen/Qwen3-Reranker-4B"  # SOTA 2025 via DeepInfra


def resolve_api_reranker_enabled(user_settings: Any) -> bool:
    """API Reranker Toggle. Default TRUE (maintains current behavior)."""
    if user_settings is None:
        return True
    advanced = getattr(user_settings, "advanced_config", None)
    if not isinstance(advanced, dict):
        return True
    return bool(advanced.get("api_reranker_enabled", True))


def resolve_api_reranker_model(user_settings: Any) -> str:
    """API reranker model. Default = Qwen/Qwen3-Reranker-4B (DeepInfra)."""
    if user_settings is None:
        return DEFAULT_API_RERANKER_MODEL
    advanced = getattr(user_settings, "advanced_config", None)
    if not isinstance(advanced, dict):
        return DEFAULT_API_RERANKER_MODEL
    value = advanced.get("api_reranker_model")
    if isinstance(value, str) and value.strip():
        return value.strip()
    return DEFAULT_API_RERANKER_MODEL

"""Unified rerank scorer — routes by model kind (local | api).

Centralizes the logic that chooses between `LocalCrossEncoderReranker` (local HF
Transformers) and `qwen_rerank` (DeepInfra/etc API), letting ALL 3 rerank
routes (main chunks, entity_seeds, fact_triples) use the same model
set in `advanced_config.reranker_model`, with the same scoring semantics
(sigmoid normalized to [0, 1]).

Typical use (in local_search, fact_triples, etc.):

    from pathyderm.retrieval.unified_scorer import score_pairs_unified

    scores = await score_pairs_unified(
        query=query_text,
        texts=[t1, t2, ...],
        model_name=addon_params.get("cross_encoder_model"),
        api_key=addon_params.get("deepinfra_api_key", ""),
    )

Returns a list of `float` scores (same size as `texts`). On a missing/
invalid model or error, returns neutral scores (0.5).
"""

from __future__ import annotations

import asyncio

from pathyderm.lib.utils import logger
from pathyderm.retrieval.reranker_catalog import get_reranker_info


def resolve_reranker_params(addon_params: dict) -> dict:
    """Resolve reranker params from addon_params.

    When the user selected a custom profile (`reranker_model='custom:<id>'`),
    `cross_encoder_model` stores the profile ID — NOT the real model name.
    rag_manager resolves the profile into `api_reranker_*`. This helper returns
    the set ready for `score_pairs_unified`.

    Returns:
        dict with keys: model_name (catalog id), api_key, base_url,
        effective_model (real name for the request body).
    """
    _ce_model = addon_params.get("cross_encoder_model") or ""
    _is_custom = str(_ce_model).startswith("custom:")
    if _is_custom and addon_params.get("api_reranker_model"):
        return {
            "model_name": _ce_model,
            "api_key": addon_params.get("api_reranker_api_key") or "",
            "base_url": addon_params.get("api_reranker_base_url") or None,
            "effective_model": addon_params.get("api_reranker_model"),
        }
    # Default path: catalog model (DeepInfra Qwen/Nemotron, or local HF).
    return {
        "model_name": _ce_model or None,
        "api_key": addon_params.get("deepinfra_api_key", "") or "",
        "base_url": None,
        "effective_model": None,
    }


async def score_pairs_unified(
    query: str,
    texts: list[str],
    model_name: str | None,
    api_key: str = "",
    base_url: str | None = None,
    effective_model: str | None = None,
) -> list[float]:
    """Score (query, text) pairs using the configured unified reranker.

    Routing by `kind`:
      - kind="api"  → `qwen_rerank` (DeepInfra HTTP, or custom base_url).
      - kind="local" (or unknown) → `LocalCrossEncoderReranker`.

    Args:
        query: question/keywords (single string).
        texts: list of candidates (strings).
        model_name: catalog model id (e.g. "Qwen/Qwen3-Reranker-4B" or
            "custom:<profile>"). Used to resolve `kind`. If None/empty,
            returns neutral scores without calling anything.
        api_key: API key. Required only for kind="api".
        base_url: custom URL of an OpenAI-compatible /v1/rerank endpoint (e.g.
            llama.cpp --reranking). None = DeepInfra inference API.
        effective_model: real model name to send in the request body
            (when model_name is a profile id like "custom:reranker", the effective
            name comes from the profile config). Default = model_name.

    Returns:
        List of scores in [0, 1], in the same order as `texts`.
        In case of error, returns `[0.5] * len(texts)` (neutral).
    """
    if not texts:
        return []
    if not model_name:
        # No model configured: neutral scores, no network.
        return [0.5] * len(texts)
    if not query:
        return [0.5] * len(texts)

    info = get_reranker_info(model_name)
    if info:
        kind = info.kind
    elif str(model_name).startswith("custom:") or "/" not in str(model_name):
        # IDs with `custom:<profile>` prefix or names without `/` (e.g. "custom:reranker",
        # "my-reranker") are not HF Hub repos — assume API.
        # These names raise HFValidationError in Transformers.
        kind = "api"
    else:
        kind = "local"  # standard HF Hub repo (org/model)

    if kind == "api":
        # API path (DeepInfra Qwen3-Reranker, or custom OpenAI-compatible).
        try:
            from pathyderm.generation.focused_qa_engine import qwen_rerank

            _model_for_api = effective_model or model_name
            scores = await qwen_rerank(
                query=query,
                documents=texts,
                api_key=api_key,
                model=_model_for_api,
                base_url=base_url,
            )
            if not scores or len(scores) != len(texts):
                logger.warning(
                    f"[UnifiedScorer] api {model_name}: invalid scores "
                    f"(expected {len(texts)}, got {len(scores) if scores else 0})"
                )
                return [0.5] * len(texts)
            return scores
        except Exception as e:
            logger.warning(f"[UnifiedScorer] api {model_name} failed: {type(e).__name__}: {e}")
            return [0.5] * len(texts)

    # Local path
    try:
        from pathyderm.retrieval.local_reranker import get_cross_encoder

        reranker = get_cross_encoder(model_name)
        if reranker is None:
            logger.info(
                f"[UnifiedScorer] local {model_name}: get_cross_encoder returned None — "
                f"neutral scores."
            )
            return [0.5] * len(texts)
        # `score_pairs` is blocking (PyTorch). Run in a thread so it doesn't block the event loop.
        return await asyncio.to_thread(reranker.score_pairs, query, texts)
    except Exception as e:
        logger.warning(f"[UnifiedScorer] local {model_name} failed: {type(e).__name__}: {e}")
        return [0.5] * len(texts)

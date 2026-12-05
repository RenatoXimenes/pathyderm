"""Unified rerank scorer — model type by kind (local

Centralizes the logic you choose between `LocalCrossEncoderReranker` (HF Transformers)
local) and `qwen_rerank` (API DeepInfra/etc), allowing ALL 3 routes of
rerank (main chunks, entity_seeds, fact_triples) use the same model
set to `advanced_config.reranker_model`, with the same semantics as
scoring (sigmoid normalized to [0.1]).

Typical use (in local_search, fact_triples, etc.):

    from pathyderm.retrieval.unified_scorer import score_pairs_unified

    scores = await score_pairs_unified(
        query=query_text,
        texts=[t1, t2, ...],
        model_name=addon_params.get("cross_encoder_model"),
        api_key=addon_params.get("deepinfra_api_key", ""),
    )

Returns a list of `float` scores (same size as `texts`)
invalid template or error, returns neutral scores (0.5).
"""

from __future__ import annotations

import asyncio

from pathyderm.lib.utils import logger
from pathyderm.retrieval.reranker_catalog import get_reranker_info


def resolve_reranker_params(addon_params: dict) -> dict:
    """Solves reranker params from addon_params.

    When the user selected a custom profile (`reranker_model='custom:<id>'`),
    `cross_encoder_model` stores the profile ID — NOT the real name of the template.
    rag_manager resolves the profile for `api_reranker_*`. This helper returns
    the set ready for `score_pairs_unified`.

    Returns:
        dict with keys: model_name ( cataloged id), api_key, base_url,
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
    # Default path: catalog model (DeepInfra Qwen/Nemotron, or HF location).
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
    """Score (query, text) pairs using the unified reranker configured.

    Roteamento por `kind`:
      - kind="api"  → `qwen_rerank` (DeepInfra HTTP, ou base_url custom).
      - kind="local" (or unknown) → `LocalCrossEncoderReranker`.

    Args:
        Query: pergunta/keywords (single string).
        texts: list of candidates (strings).
        model_name: catalog model id (e.g. "Qwen/Qwen3-Reranker-4B" or
            "custom:<profile>"). Used to solve `kind`. If None/vazio,
            Returns neutral scores without calling anything.
        api_key: API key. Required only for kind="api".
        base_url: custom URL to endpoint OpenAI-compatible /v1/rerank (e.g.
            llama.cpp --reranking). None = DeepInfra inference API.
        effective_model: real name of the template to pass on the request body
            (when model_name is profile id as "custom:reranker", the name
            effective comes from profile config). Default = model_name.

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
        # "my-reranker") are not repos HF Hub — assumes API
        # These names shoot HFValidationError in Transformers.
        kind = "api"
    else:
        kind = "local"  # repo HF Hub standard (org/model)

    if kind == "api":
        # API path (DeepInfra Qwen3-Reranker, ou custom OpenAI-compatible).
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
                    f"[UnifiedScorer] api {model_name}: scores inválidos "
                    f"(esperado {len(texts)}, recebido {len(scores) if scores else 0})"
                )
                return [0.5] * len(texts)
            return scores
        except Exception as e:
            logger.warning(f"[UnifiedScorer] api {model_name} falhou: {type(e).__name__}: {e}")
            return [0.5] * len(texts)

    # Local path
    try:
        from pathyderm.retrieval.local_reranker import get_cross_encoder

        reranker = get_cross_encoder(model_name)
        if reranker is None:
            logger.info(
                f"[UnifiedScorer] local {model_name}: get_cross_encoder retornou None — "
                f"scores neutros."
            )
            return [0.5] * len(texts)
        # `score_pairs` is blocking (PyTorch). Thread wheel not to lock event loop.
        return await asyncio.to_thread(reranker.score_pairs, query, texts)
    except Exception as e:
        logger.warning(f"[UnifiedScorer] local {model_name} falhou: {type(e).__name__}: {e}")
        return [0.5] * len(texts)

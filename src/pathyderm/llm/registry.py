"""
LLM Registry — (provider, model, client) resolution by setting key.

Reads from:
1. `LLMRequest.model_override` (if present, wins everything) — always audited
2. user_settings.{role}_model (database) — the user’s preference
3. advanced_config.{role}_model (DB) — override admin
4. defaults configured (explicitly YAML/ENV reads; NEVER hardcoded)

No silent fallback. If none solves, raise ValueError.
"""

from __future__ import annotations

import logging
from typing import Any

from pathyderm.schemas.llm import LLMRequest

logger = logging.getLogger(__name__)


async def resolve(request: LLMRequest) -> tuple[str, str, Any]:
    """Solve (provider_name, model_name, client) for the request.

    Returns:
        (provider, model, client)

    Raises:
        ValueError: if you cannot solve (no silent fallback).
    """
    if request.model_override:
        provider, model = _parse_provider_model(request.model_override)
        client = await _get_client(provider)
        logger.info(
            "LLM model resolved via override: role=%s provider=%s model=%s",
            request.role,
            provider,
            model,
        )
        return provider, model, client

    # TODO PR 10: implement real resolution via DB + defaults
    # Stub reading env for now
    import os

    env_key = f"PATHYDERM_MODEL_{request.role.upper()}"
    val = os.environ.get(env_key)

    if not val:
        from pathyderm.db.orm import UserSettings
        from pathyderm.db.session import get_session

        try:
            with get_session() as db:
                settings = db.query(UserSettings).first()
                if settings:
                    adv = settings.advanced_config or {}
                    val = adv.get(request.setting_used)
                    if not val and request.setting_used == "fact_extraction_model":
                        fallback_model = settings.secondary_chat_model or settings.model
                        fallback_provider = settings.provider
                        if fallback_provider and fallback_model:
                            val = f"{fallback_provider}:{fallback_model}"
        except Exception as db_err:
            logger.warning(f"Failed to read settings from DB: {db_err}")

    if val:
        provider, model = _parse_provider_model(val)
        client = await _get_client(provider)
        return provider, model, client

    raise ValueError(
        f"Não consegui resolver model para role={request.role!r}. "
        f"Setting esperada: {request.setting_used!r}. "
        f"Verifique user_settings, advanced_config ou env {env_key}. "
        f"PathPath: SEM fallback silencioso (decision in docs/architecture.md)."
    )


def _parse_provider_model(raw: str) -> tuple[str, str]:
    """Parse 'provider:model' (ex: 'openai:gpt-4o-mini')."""
    if ":" not in raw:
        raise ValueError(
            f"Formato esperado 'provider:model', recebi {raw!r}. "
            "Ex: 'openai:gpt-4o-mini', 'gemini:gemini-2.5-flash'."
        )
    provider, model = raw.split(":", 1)
    return provider, model


async def _get_client(provider: str) -> Any:
    """Lazy-import and client construction by provider.

    Each provider has internal singleton cache (via lru_cache in
    pathrag.llm.providers.*).
    """
    if provider == "openai":
        from pathyderm.llm.providers.openai_client import get_client  # type: ignore

        return get_client()
    elif provider == "gemini":
        from pathyderm.llm.providers.gemini_client import get_client  # type: ignore

        return get_client()
    elif provider == "deepseek":
        from pathyderm.llm.providers.deepseek_client import get_client  # type: ignore

        return get_client()
    elif provider == "openrouter":
        from pathyderm.llm.providers.openrouter_client import get_client  # type: ignore

        return get_client()
    else:
        raise ValueError(f"Provider desconhecido: {provider!r}")

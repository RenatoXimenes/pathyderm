"""
Gemini provider adapter.

WARNING: Gemini has two paths:
1. API traditional key (genai.Client) — implemented here
2. OAuth Code Assist (free tier Gemini Code) — is in
   `pathrag.core.llm.gemini` legado (672 linhas, OAuth complexo).

This adapter covers the path 1. Migration of the OAuth becomes as TODO PR 10b.

Supported models: gemini-2.5-flash, gemini-2.5-pro, gemini-3-*-preview.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Any

from pathyderm.config import get_settings
from pathyderm.llm.pricing import compute_cost
from pathyderm.schemas.llm import LLMRequest, LLMResponse, Message, MessageRole

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_client():
    """google.genai.Client singleton."""
    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError("google-genai package não instalado. `uv add google-genai`") from exc

    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY não setado.")
    return genai.Client(api_key=settings.gemini_api_key)


def _build_contents(messages: list[Message]) -> tuple[str | None, list[dict]]:
    """Gemini separates system prompt from the rest; converts Message -> contents."""
    system: str | None = None
    contents: list[dict] = []
    for m in messages:
        role = m.role.value if hasattr(m.role, "value") else str(m.role)
        if role == MessageRole.SYSTEM.value:
            system = (system + "\n" if system else "") + m.content
            continue
        # Gemini uses 'user'/ 'model' instead of 'user'/ 'assistant'
        gemini_role = "model" if role == MessageRole.ASSISTANT.value else "user"
        contents.append(
            {
                "role": gemini_role,
                "parts": [{"text": m.content}],
            }
        )
    return system, contents


async def call(client, model: str, request: LLMRequest) -> LLMResponse:
    from google.genai import types

    system, contents = _build_contents(request.messages)
    config_kwargs: dict[str, Any] = {}
    if system:
        config_kwargs["system_instruction"] = system
    if request.temperature is not None:
        config_kwargs["temperature"] = request.temperature
    if request.max_tokens is not None:
        config_kwargs["max_output_tokens"] = request.max_tokens

    config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None

    response = await client.aio.models.generate_content(
        model=model,
        contents=contents,
        config=config,
    )

    text = response.text or ""
    usage = getattr(response, "usage_metadata", None)
    input_tokens = (usage.prompt_token_count or 0) if usage else 0
    output_tokens = (usage.candidates_token_count or 0) if usage else 0

    cost = compute_cost("gemini", model, input_tokens, output_tokens)

    finish_reason = None
    if response.candidates:
        fr = response.candidates[0].finish_reason
        finish_reason = fr.name if hasattr(fr, "name") else str(fr) if fr else None

    return LLMResponse(
        text=text,
        provider="gemini",
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=0,
        cost_usd=cost,
        finish_reason=finish_reason,
        raw_id=None,
    )


async def stream(client, model: str, request: LLMRequest) -> AsyncIterator:
    from google.genai import types

    system, contents = _build_contents(request.messages)
    config_kwargs: dict[str, Any] = {}
    if system:
        config_kwargs["system_instruction"] = system
    if request.temperature is not None:
        config_kwargs["temperature"] = request.temperature
    if request.max_tokens is not None:
        config_kwargs["max_output_tokens"] = request.max_tokens

    config = types.GenerateContentConfig(**config_kwargs) if config_kwargs else None

    finish_reason: str | None = None
    input_tokens = 0
    output_tokens = 0

    async for chunk in await client.aio.models.generate_content_stream(
        model=model, contents=contents, config=config
    ):
        if chunk.text:
            yield chunk.text
        if chunk.candidates:
            fr = chunk.candidates[0].finish_reason
            if fr:
                finish_reason = fr.name if hasattr(fr, "name") else str(fr)
        usage = getattr(chunk, "usage_metadata", None)
        if usage:
            input_tokens = usage.prompt_token_count or input_tokens
            output_tokens = usage.candidates_token_count or output_tokens

    cost = compute_cost("gemini", model, input_tokens, output_tokens)
    yield {
        "finish_reason": finish_reason,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": float(cost) if cost else None,
    }

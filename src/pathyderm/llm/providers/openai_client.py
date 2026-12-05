"""
OpenAI provide adapter for the dispatcher Pathyderm.

Displays:
- get_client(): singleton AsyncOpenAI
- call(client, model, request) -> LLMResponse
- stream(client, model, request) -> AsyncIterator[str | dict]

Dependency: openai>=1.0
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Any

from pathyderm.config import get_settings
from pathyderm.llm.pricing import compute_cost
from pathyderm.schemas.llm import LLMRequest, LLMResponse, Message

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_client():
    """AsyncOpenAI singleton."""
    try:
        from openai import AsyncOpenAI
    except ImportError as exc:
        raise RuntimeError("openai package não instalado. `uv add openai`") from exc

    settings = get_settings()
    if not settings.openai_api_key:
        raise RuntimeError("OPENAI_API_KEY não setado. Defina no .env.")
    return AsyncOpenAI(api_key=settings.openai_api_key)


def _msg_to_openai(messages: list[Message]) -> list[dict]:
    out: list[dict] = []
    for m in messages:
        role = m.role.value if hasattr(m.role, "value") else str(m.role)
        d: dict[str, Any] = {"role": role, "content": m.content}
        if m.name:
            d["name"] = m.name
        if m.tool_call_id:
            d["tool_call_id"] = m.tool_call_id
        out.append(d)
    return out


async def call(client, model: str, request: LLMRequest) -> LLMResponse:
    """Synchronous call (non-streaming)."""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": _msg_to_openai(request.messages),
    }
    if request.temperature is not None:
        kwargs["temperature"] = request.temperature
    if request.max_tokens is not None:
        kwargs["max_tokens"] = request.max_tokens

    completion = await client.chat.completions.create(**kwargs)
    choice = completion.choices[0]

    text = choice.message.content or ""
    input_tokens = completion.usage.prompt_tokens if completion.usage else 0
    output_tokens = completion.usage.completion_tokens if completion.usage else 0

    cost = compute_cost("openai", model, input_tokens, output_tokens)

    return LLMResponse(
        text=text,
        provider="openai",
        model=model,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        latency_ms=0,  # dispatcher measures; provider does not need
        cost_usd=cost,
        finish_reason=choice.finish_reason,
        raw_id=completion.id,
        tool_calls=[],  # TODO: Parse tool_calls when we activate
    )


async def stream(client, model: str, request: LLMRequest) -> AsyncIterator:
    """Stream chunks. Yields str (content) and dict at the end (metadata)."""
    kwargs: dict[str, Any] = {
        "model": model,
        "messages": _msg_to_openai(request.messages),
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if request.temperature is not None:
        kwargs["temperature"] = request.temperature
    if request.max_tokens is not None:
        kwargs["max_tokens"] = request.max_tokens

    finish_reason: str | None = None
    input_tokens = 0
    output_tokens = 0

    async for event in await client.chat.completions.create(**kwargs):
        if event.choices:
            delta = event.choices[0].delta
            if delta and delta.content:
                yield delta.content
            if event.choices[0].finish_reason:
                finish_reason = event.choices[0].finish_reason
        if event.usage:
            input_tokens = event.usage.prompt_tokens or 0
            output_tokens = event.usage.completion_tokens or 0

    cost = compute_cost("openai", model, input_tokens, output_tokens)
    yield {
        "finish_reason": finish_reason,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": float(cost) if cost else None,
    }

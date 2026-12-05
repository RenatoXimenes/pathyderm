"""
LLM Dispatcher — single entry point for LLM calls in Pathyderm.

Every LLM call (sync or streaming) goes through here. Ensures:
- Provider/model resolution via `registry` (without hardcode on call site)
- Audit no `finally` (covers error, cancellation, partial)
- Calculation of cost via `pricing`
- No hidden fallback (provider does not decide; explicit policy above)

Uso:
    from pathyderm.llm import dispatch
    response = await dispatch(LLMRequest(role="synthesis", setting_used="synthesis_model", messages=[...]))

Streaming:
    async for chunk in dispatch_stream(LLMRequest(...)):
        ...
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from pathyderm.schemas.llm import (
    LLMAuditEvent,
    LLMRequest,
    LLMResponse,
    LLMStatus,
)

logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------------
# Provider resolution — placeholder until register is populated
# ----------------------------------------------------------------------------
async def _resolve_provider(request: LLMRequest) -> tuple[str, str, Any]:
    """Solve (provider_name, model_name, client) for the request.

    Read from `pathrag.llm.registry`. If model_override is set, use.
    Otherwise, consult setting_used.
    """
    # TODO PR 10: implementar registry real. Por enquanto stub.
    from pathyderm.llm.registry import resolve as registry_resolve  # type: ignore

    return await registry_resolve(request)


def _hash_prompt(messages: list) -> str:
    """Prompt deterministic hash (does not store raw prompt)."""
    h = hashlib.sha256()
    for m in messages:
        h.update(m.role.value.encode() if hasattr(m.role, "value") else str(m.role).encode())
        h.update(b"\x00")
        h.update(m.content.encode())
        h.update(b"\x01")
    return h.hexdigest()[:32]  # 128 bits enough for deduplicação/audit


# ----------------------------------------------------------------------------
# Sync dispatch
# ----------------------------------------------------------------------------
async def dispatch(request: LLMRequest) -> LLMResponse:
    """Run a synchronous LLM call with guaranteed audit.

    Raises:
        Exception: re-raise from the exception of the provider, but ALWAYS after issuing audit.
    """
    if request.trace_id is None:
        raise ValueError(
            "LLMRequest.trace_id é obrigatório. "
            "Em FastAPI, vem do middleware; em CLI, gera explicitamente."
        )

    provider_name, model_name, client = await _resolve_provider(request)
    prompt_hash = _hash_prompt(request.messages)
    started = time.monotonic()

    status: LLMStatus = "ok"
    error_type: str | None = None
    error_message: str | None = None
    response: LLMResponse | None = None

    try:
        response = await _call_provider(client, provider_name, model_name, request)
        return response
    except Exception as exc:
        status = "error"
        error_type = type(exc).__name__
        error_message = str(exc)[:500]
        raise
    finally:
        latency_ms = int((time.monotonic() - started) * 1000)
        await _emit_audit(
            request=request,
            response=response,
            status=status,
            prompt_hash=prompt_hash,
            latency_ms=latency_ms,
            provider=provider_name,
            model=model_name,
            error_type=error_type,
            error_message=error_message,
        )


# ----------------------------------------------------------------------------
# Streaming dispatch
# ----------------------------------------------------------------------------
async def dispatch_stream(request: LLMRequest) -> AsyncIterator[str]:
    """Runs call LLM on streaming with guaranteed audit.

    Status can be "partial" if the stream starts but connection falls before it ends.
    """
    if request.trace_id is None:
        raise ValueError("LLMRequest.trace_id é obrigatório.")

    provider_name, model_name, client = await _resolve_provider(request)
    prompt_hash = _hash_prompt(request.messages)
    started = time.monotonic()

    status: LLMStatus = "ok"
    error_type: str | None = None
    error_message: str | None = None
    accumulated: list[str] = []
    finish_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Any = None

    try:
        async for chunk in _stream_provider(client, provider_name, model_name, request):
            if isinstance(chunk, str):
                accumulated.append(chunk)
                yield chunk
            elif isinstance(chunk, dict):
                # Provider sinalizou final (finish_reason, usage, etc.)
                finish_reason = chunk.get("finish_reason")
                input_tokens = chunk.get("input_tokens")
                output_tokens = chunk.get("output_tokens")
                cost_usd = chunk.get("cost_usd")
        # Stream terminou normalmente
        if not finish_reason:
            status = "partial"  # dropped without explicit finish_reason
    except Exception as exc:
        if accumulated:
            status = "partial"
        else:
            status = "error"
        error_type = type(exc).__name__
        error_message = str(exc)[:500]
        raise
    finally:
        latency_ms = int((time.monotonic() - started) * 1000)
        # Builds LLMPartial response to audit only
        partial_response: LLMResponse | None = None
        if accumulated:
            from decimal import Decimal

            partial_response = LLMResponse(
                text="".join(accumulated),
                provider=provider_name,
                model=model_name,
                input_tokens=input_tokens or 0,
                output_tokens=output_tokens or 0,
                latency_ms=latency_ms,
                cost_usd=Decimal(str(cost_usd)) if cost_usd is not None else None,
                finish_reason=finish_reason,
                raw_id=None,
            )
        await _emit_audit(
            request=request,
            response=partial_response,
            status=status,
            prompt_hash=prompt_hash,
            latency_ms=latency_ms,
            provider=provider_name,
            model=model_name,
            error_type=error_type,
            error_message=error_message,
        )


# ----------------------------------------------------------------------------
# Provider call (delega para pathrag.llm.providers.*)
# ----------------------------------------------------------------------------
_PROVIDERS = {
    "openai": "pathyderm.llm.providers.openai_client",
    "deepseek": "pathyderm.llm.providers.deepseek_client",
    "openrouter": "pathyderm.llm.providers.openrouter_client",
    "gemini": "pathyderm.llm.providers.gemini_client",
}


async def _call_provider(
    client: Any, provider: str, model: str, request: LLMRequest
) -> LLMResponse:
    """Call the concrete provider."""
    module_path = _PROVIDERS.get(provider)
    if not module_path:
        raise NotImplementedError(
            f"Provider {provider!r} sem adapter. Suportados: {list(_PROVIDERS)}"
        )
    import importlib

    module = importlib.import_module(module_path)
    return await module.call(client, model, request)


async def _stream_provider(
    client: Any, provider: str, model: str, request: LLMRequest
) -> AsyncIterator:
    """Stream from the concrete supply."""
    module_path = _PROVIDERS.get(provider)
    if not module_path:
        raise NotImplementedError(
            f"Provider {provider!r} sem adapter. Suportados: {list(_PROVIDERS)}"
        )
    import importlib

    module = importlib.import_module(module_path)
    async for chunk in module.stream(client, model, request):
        yield chunk


# ----------------------------------------------------------------------------
# Audit emit (does not block if failed)
# ----------------------------------------------------------------------------
async def _emit_audit(
    *,
    request: LLMRequest,
    response: LLMResponse | None,
    status: LLMStatus,
    prompt_hash: str,
    latency_ms: int,
    provider: str,
    model: str,
    error_type: str | None,
    error_message: str | None,
) -> None:
    """Issue audit. DO NOT drop LLM call if sink fails."""
    try:
        from pathyderm.llm.audit import emit_audit_event  # lazy import

        event = LLMAuditEvent(
            role=request.role,
            setting_used=request.setting_used,
            provider=provider,
            model=model,
            prompt_hash=prompt_hash,
            input_tokens=response.input_tokens if response else None,
            output_tokens=response.output_tokens if response else None,
            latency_ms=latency_ms,
            cost_usd=response.cost_usd if response else None,
            trace_id=request.trace_id or "unknown",
            parent_trace_id=request.parent_trace_id,
            status=status,
            error_type=error_type,
            error_message=error_message,
            metadata=request.metadata,
        )
        await emit_audit_event(event)
    except Exception as audit_exc:
        # Audit failed; log but do NOT propagate
        logger.error(
            "LLM audit emit FAILED for trace_id=%s: %s",
            request.trace_id,
            audit_exc,
            exc_info=True,
        )

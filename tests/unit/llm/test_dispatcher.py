"""
LLM dispatcher tests — covers the cases required by GPT-5.5 Round 4:

1. sucesso grava audit event
2. provider error record audit event with status=error
3. streaming parcial grava status=partial corretamente
4. unsolved provider raises explicit ValueError
5. compute_cost preserva Decimal
6. Mandatory trace_id (raise if None)
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from pathyderm.llm.dispatcher import dispatch, dispatch_stream
from pathyderm.llm.pricing import compute_cost
from pathyderm.schemas.llm import LLMRequest, LLMResponse, Message, MessageRole


# ============================================================================
# Fixtures
# ============================================================================
def _make_request(**overrides) -> LLMRequest:
    defaults = {
        "role": "synthesis",
        "setting_used": "synthesis_model",
        "messages": [Message(role=MessageRole.USER, content="hello")],
        "trace_id": "test-trace-001",
    }
    defaults.update(overrides)
    return LLMRequest(**defaults)


def _fake_response() -> LLMResponse:
    return LLMResponse(
        text="response text",
        provider="openai",
        model="gpt-4o-mini",
        input_tokens=10,
        output_tokens=20,
        latency_ms=0,
        cost_usd=Decimal("0.0001"),
        finish_reason="stop",
        raw_id="cmpl-123",
    )


# ============================================================================
# Q.6 trace_id mandatory
# ============================================================================
@pytest.mark.asyncio
async def test_dispatch_raises_if_trace_id_missing():
    req = _make_request(trace_id=None)
    with pytest.raises(ValueError, match="trace_id is required"):
        await dispatch(req)


# ============================================================================
# Q.4 unsolved provider
# ============================================================================
@pytest.mark.asyncio
async def test_dispatch_raises_explicit_when_provider_not_resolvable(monkeypatch):
    """The registry raises ValueError when neither environment variables nor a model override are set."""
    # Remove any template env
    for k in list(__import__("os").environ.keys()):
        if k.startswith("PATHYDERM_MODEL_"):
            monkeypatch.delenv(k, raising=False)

    req = _make_request()
    with pytest.raises(ValueError, match="resolve model"):
        await dispatch(req)


# ============================================================================
# Q.1 success record audit
# ============================================================================
@pytest.mark.asyncio
async def test_dispatch_emits_audit_on_success(monkeypatch):
    audit_calls = []

    async def fake_emit(event):
        audit_calls.append(event)

    monkeypatch.setattr("pathyderm.llm.audit.emit_audit_event", fake_emit)

    async def fake_resolve(req):
        return ("openai", "gpt-4o-mini", object())

    async def fake_call(client, provider, model, request):
        return _fake_response()

    monkeypatch.setattr("pathyderm.llm.dispatcher._resolve_provider", fake_resolve)
    monkeypatch.setattr("pathyderm.llm.dispatcher._call_provider", fake_call)

    req = _make_request()
    response = await dispatch(req)

    assert response.text == "response text"
    assert len(audit_calls) == 1
    event = audit_calls[0]
    assert event.status == "ok"
    assert event.role == "synthesis"
    assert event.provider == "openai"
    assert event.model == "gpt-4o-mini"
    assert event.input_tokens == 10
    assert event.output_tokens == 20
    assert event.cost_usd == Decimal("0.0001")
    assert event.error_type is None


# ============================================================================
# Q.2 provider error → audit with status=error
# ============================================================================
@pytest.mark.asyncio
async def test_dispatch_emits_audit_on_provider_error(monkeypatch):
    audit_calls = []

    async def fake_emit(event):
        audit_calls.append(event)

    monkeypatch.setattr("pathyderm.llm.audit.emit_audit_event", fake_emit)

    async def fake_resolve(req):
        return ("openai", "gpt-4o-mini", object())

    async def fake_call(*args, **kwargs):
        raise RuntimeError("API timeout")

    monkeypatch.setattr("pathyderm.llm.dispatcher._resolve_provider", fake_resolve)
    monkeypatch.setattr("pathyderm.llm.dispatcher._call_provider", fake_call)

    req = _make_request()
    with pytest.raises(RuntimeError, match="API timeout"):
        await dispatch(req)

    assert len(audit_calls) == 1
    event = audit_calls[0]
    assert event.status == "error"
    assert event.error_type == "RuntimeError"
    assert "API timeout" in event.error_message
    # Zero metrics pq did not arrive response
    assert event.input_tokens is None
    assert event.output_tokens is None


# ============================================================================
# Q.3 streaming parcial → status=partial
# ============================================================================
@pytest.mark.asyncio
async def test_dispatch_stream_emits_partial_when_no_finish_reason(monkeypatch):
    audit_calls = []

    async def fake_emit(event):
        audit_calls.append(event)

    monkeypatch.setattr("pathyderm.llm.audit.emit_audit_event", fake_emit)

    async def fake_resolve(req):
        return ("openai", "gpt-4o-mini", object())

    async def fake_stream(client, provider, model, request):
        # Stream delivery 2 chunks but DO NOT issue finish_reason
        yield "Hello "
        yield "world"
        # Without a final result containing finish_reason, report partial status.

    monkeypatch.setattr("pathyderm.llm.dispatcher._resolve_provider", fake_resolve)
    monkeypatch.setattr("pathyderm.llm.dispatcher._stream_provider", fake_stream)

    req = _make_request()
    chunks = [c async for c in dispatch_stream(req)]
    assert chunks == ["Hello ", "world"]

    assert len(audit_calls) == 1
    assert audit_calls[0].status == "partial"


@pytest.mark.asyncio
async def test_dispatch_stream_emits_ok_with_finish_reason(monkeypatch):
    audit_calls = []

    async def fake_emit(event):
        audit_calls.append(event)

    monkeypatch.setattr("pathyderm.llm.audit.emit_audit_event", fake_emit)

    async def fake_resolve(req):
        return ("openai", "gpt-4o-mini", object())

    async def fake_stream(client, provider, model, request):
        yield "Hello"
        yield {
            "finish_reason": "stop",
            "input_tokens": 5,
            "output_tokens": 1,
            "cost_usd": 0.0001,
        }

    monkeypatch.setattr("pathyderm.llm.dispatcher._resolve_provider", fake_resolve)
    monkeypatch.setattr("pathyderm.llm.dispatcher._stream_provider", fake_stream)

    req = _make_request()
    chunks = [c async for c in dispatch_stream(req)]
    assert chunks == ["Hello"]

    assert len(audit_calls) == 1
    assert audit_calls[0].status == "ok"


# ============================================================================
# Q.5 compute_cost preserva Decimal
# ============================================================================
def test_compute_cost_returns_decimal():
    cost = compute_cost("openai", "gpt-4o-mini", input_tokens=1000, output_tokens=500)
    assert isinstance(cost, Decimal)
    # 1000/1M * 0.15 + 500/1M * 0.60 = 0.00015 + 0.00030 = 0.00045
    assert cost == Decimal("0.000450")


def test_compute_cost_unknown_model_returns_none():
    cost = compute_cost("openai", "gpt-99-fake", input_tokens=100, output_tokens=50)
    assert cost is None


# ============================================================================
# Audit sink fail NO drop disatch
# ============================================================================
@pytest.mark.asyncio
async def test_dispatch_returns_response_even_if_audit_fails(monkeypatch):
    """Absolute rule: audit sink fails logga but does not propagate."""

    async def broken_emit(event):
        raise RuntimeError("audit DB down")

    monkeypatch.setattr("pathyderm.llm.audit.emit_audit_event", broken_emit)

    async def fake_resolve(req):
        return ("openai", "gpt-4o-mini", object())

    async def fake_call(*args, **kwargs):
        return _fake_response()

    monkeypatch.setattr("pathyderm.llm.dispatcher._resolve_provider", fake_resolve)
    monkeypatch.setattr("pathyderm.llm.dispatcher._call_provider", fake_call)

    req = _make_request()
    response = await dispatch(req)
    assert response.text == "response text"

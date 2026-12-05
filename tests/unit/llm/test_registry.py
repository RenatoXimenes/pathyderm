"""
Register tests — provider/model. resolution
"""

from __future__ import annotations

import pytest

from pathyderm.llm.registry import _parse_provider_model, resolve
from pathyderm.schemas.llm import LLMRequest, Message, MessageRole


def _req(**overrides):
    defaults = {
        "role": "synthesis",
        "setting_used": "synthesis_model",
        "messages": [Message(role=MessageRole.USER, content="x")],
        "trace_id": "t1",
    }
    defaults.update(overrides)
    return LLMRequest(**defaults)


# ============================================================================
# Parser
# ============================================================================
def test_parse_provider_model_ok():
    assert _parse_provider_model("openai:gpt-4o-mini") == ("openai", "gpt-4o-mini")


def test_parse_provider_model_with_slash_in_model():
    """openrouter uses `openrouter:google/gemini-2.5-flash` format."""
    p, m = _parse_provider_model("openrouter:google/gemini-2.5-flash")
    assert p == "openrouter"
    assert m == "google/gemini-2.5-flash"


def test_parse_provider_model_invalid():
    with pytest.raises(ValueError, match="Expected format"):
        _parse_provider_model("invalido-sem-colon")


# ============================================================================
# Resolve
# ============================================================================
@pytest.mark.asyncio
async def test_resolve_via_model_override(monkeypatch):
    # mock get_client to avoid instantiate OpenAI
    async def fake_client(provider):
        return f"client-{provider}"

    monkeypatch.setattr("pathyderm.llm.registry._get_client", fake_client)

    req = _req(model_override="openai:gpt-4o-mini")
    provider, model, client = await resolve(req)

    assert provider == "openai"
    assert model == "gpt-4o-mini"
    assert client == "client-openai"


@pytest.mark.asyncio
async def test_resolve_via_env(monkeypatch):
    monkeypatch.setenv("PATHYDERM_MODEL_SYNTHESIS", "openai:gpt-4o-mini")

    async def fake_client(provider):
        return f"client-{provider}"

    monkeypatch.setattr("pathyderm.llm.registry._get_client", fake_client)

    req = _req()
    provider, model, _ = await resolve(req)
    assert provider == "openai"
    assert model == "gpt-4o-mini"


@pytest.mark.asyncio
async def test_resolve_raises_when_nothing_configured(monkeypatch):
    monkeypatch.delenv("PATHYDERM_MODEL_SYNTHESIS", raising=False)

    req = _req()
    with pytest.raises(ValueError, match="resolve model"):
        await resolve(req)

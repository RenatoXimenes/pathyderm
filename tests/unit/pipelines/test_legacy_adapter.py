"""LegacyPipelineAdapter tests — do not touch the actual kg_query_stream.

Use a monkeypatched kg_query_stream to verify:
1. Ensure that adaptive maps events legacy → new types correctly
2. Ensure that adaptive issues Started + Final/Error
3. Garantir que respeita cancel_token
4. Ensure parser tolerates bytes/dict/string
5. Ensure that LegacyResources is resolved via context.resources['legacy']
6. Garantir que stream_kwargs inclui hashing_kv, full_docs_db, chunks_vdb
7. Garantir que QueryParam recebe top_k, document_ids, budgets
"""

from __future__ import annotations

import json

import pytest

from pathyderm.pipelines import PipelineConfig, PipelineContext, PipelineRequest
from pathyderm.pipelines.legacy_adapter import (
    LegacyPipelineAdapter,
    LegacyResources,
)
from pathyderm.streaming.events import (
    Error,
    Final,
    RawEvent,
    Retrieved,
    Started,
    Status,
    Thinking,
    TokenDelta,
)


# ============================================================================
# Fakes
# ============================================================================
class _FakeRag:
    """Minimum necessary for adapter._build_stream_kwargs not to crash."""

    def __init__(self):
        self.global_config = {"language": "pt-BR"}
        self.chunk_entity_relation_graph = "graph"
        self.entities_vdb = "ev"
        self.relationships_vdb = "rv"
        self.chunks_vdb = "cv"
        self.text_chunks = "tc"
        self.full_docs = "fd"
        self.llm_response_cache = "cache"
        self.embedding_func = "ef"

        async def _llm(prompt, **kwargs):
            return ""

        self.llm_model_func = _llm


def _make_resources(
    *,
    global_config: dict | None = None,
    query_param_kwargs: dict | None = None,
) -> LegacyResources:
    """Create LegacyResources with test defaults."""
    return LegacyResources(
        rag=_FakeRag(),
        global_config=global_config or {"llm_model_func": "fn", "addon_params": {}},
        query_param_kwargs=query_param_kwargs or {},
    )


def _ctx_with_resources(resources: LegacyResources) -> PipelineContext:
    return PipelineContext(
        trace_id="t-abc",
        request_id="r-1",
        resources={"legacy": resources},
    )


# ============================================================================
# Parsing
# ============================================================================
def test_parse_legacy_chunk_string():
    adapter = LegacyPipelineAdapter()
    line = json.dumps({"type": "token", "content": "x"}) + "\n"
    event = adapter._parse_legacy_chunk(line)
    assert isinstance(event, TokenDelta)
    assert event.content == "x"


def test_parse_legacy_chunk_bytes():
    adapter = LegacyPipelineAdapter()
    line = (json.dumps({"type": "thinking", "step": {"id": "x"}}) + "\n").encode("utf-8")
    event = adapter._parse_legacy_chunk(line)
    assert isinstance(event, Thinking)


def test_parse_legacy_chunk_dict_passthrough():
    adapter = LegacyPipelineAdapter()
    event = adapter._parse_legacy_chunk({"type": "meta", "data": {"x": 1}})
    assert isinstance(event, Status)


def test_parse_legacy_chunk_invalid_json_returns_none():
    adapter = LegacyPipelineAdapter()
    assert adapter._parse_legacy_chunk("not json {[") is None


def test_parse_legacy_chunk_empty_returns_none():
    adapter = LegacyPipelineAdapter()
    assert adapter._parse_legacy_chunk("") is None
    assert adapter._parse_legacy_chunk("\n") is None
    assert adapter._parse_legacy_chunk(b"") is None


def test_parse_legacy_chunk_unknown_type_becomes_raw():
    adapter = LegacyPipelineAdapter()
    line = json.dumps({"type": "future_event", "x": 1}) + "\n"
    event = adapter._parse_legacy_chunk(line)
    assert isinstance(event, RawEvent)


# ============================================================================
# Resource resolution: context.resources['legacy'] is the official path
# ============================================================================
def test_resolve_legacy_resources_from_context():
    adapter = LegacyPipelineAdapter()
    resources = _make_resources()
    ctx = _ctx_with_resources(resources)
    assert adapter._resolve_legacy_resources(ctx) is resources


def test_resolve_legacy_resources_fallback_to_rag_resolver():
    """rag_resolver is a back-compat way to test."""
    fake_rag = _FakeRag()
    adapter = LegacyPipelineAdapter(rag_resolver=lambda: fake_rag)
    ctx = PipelineContext(trace_id="t")  # resources vazio
    resources = adapter._resolve_legacy_resources(ctx)
    assert resources is not None
    assert resources.rag is fake_rag


def test_resolve_legacy_resources_returns_none_when_unset():
    adapter = LegacyPipelineAdapter()
    ctx = PipelineContext(trace_id="t")
    assert adapter._resolve_legacy_resources(ctx) is None


# ============================================================================
# stream_kwargs: shape espelha exatamente chats/routes.py
# ============================================================================
def test_build_stream_kwargs_includes_hashing_kv_and_full_docs():
    """gpt-5.5 finding HIGH#2: API passa hashing_kv + full_docs_db."""
    adapter = LegacyPipelineAdapter()
    resources = _make_resources()
    request = PipelineRequest(query="x")
    kw = adapter._build_stream_kwargs(resources, request)
    assert kw["hashing_kv"] == "cache"
    assert kw["full_docs_db"] == "fd"
    assert kw["chunks_vdb"] == "cv"


def test_build_stream_kwargs_forwards_query_param_kwargs():
    """gpt-5.5 finding HIGH#3: top_k, document_ids, budgets do API ficam no QueryParam."""
    adapter = LegacyPipelineAdapter()
    resources = _make_resources(
        query_param_kwargs={
            "mode": "hybrid",
            "top_k": 25,
            "document_ids": ["d1", "d2"],
            "max_token_for_text_unit": 4000,
            "max_token_for_global_context": 8000,
            "max_token_for_local_context": 4000,
        }
    )
    request = PipelineRequest(
        query="x",
        history=[{"role": "user", "content": "antes"}],
    )
    kw = adapter._build_stream_kwargs(resources, request)
    qp = kw["query_param"]
    # QueryParam received exactly what API passes
    assert qp.top_k == 25
    assert qp.document_ids == ["d1", "d2"]
    assert qp.max_token_for_text_unit == 4000
    assert qp.history_messages == [{"role": "user", "content": "antes"}]
    assert qp.stream is True


# ============================================================================
# run() — fluxo completo via fake legacy
# ============================================================================
@pytest.mark.asyncio
async def test_run_emits_started_then_legacy_then_final(monkeypatch):
    """Adapter envolve fake legacy stream e mapeia events corretamente."""
    captured_kwargs = {}

    async def fake_kg_query_stream(query, **kwargs):
        captured_kwargs.update(kwargs)
        yield json.dumps({"type": "thinking", "step": {"id": "rewrite"}}) + "\n"
        yield json.dumps({"type": "context", "data": [{"document_id": "d1"}]}) + "\n"
        yield json.dumps({"type": "token", "content": "olá "}) + "\n"
        yield json.dumps({"type": "token", "content": "mundo"}) + "\n"

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    adapter = LegacyPipelineAdapter()
    ctx = _ctx_with_resources(_make_resources())

    events = []
    async for ev in adapter.run(
        PipelineRequest(query="quem é maria?", history=[{"role": "user", "content": "x"}]),
        PipelineConfig(),
        ctx,
    ):
        events.append(ev)

    # Started + 4 legacy events + Final
    assert len(events) == 6
    assert isinstance(events[0], Started)
    assert events[0].pipeline_name == "legacy"
    assert events[0].trace_id == "t-abc"
    assert isinstance(events[1], Thinking)
    assert isinstance(events[2], Retrieved)
    assert events[2].source_items == [{"document_id": "d1"}]
    assert isinstance(events[3], TokenDelta)
    assert events[3].content == "olá "
    assert isinstance(events[4], TokenDelta)
    assert events[4].content == "mundo"
    assert isinstance(events[5], Final)
    assert events[5].metadata["adapter"] == "legacy"
    assert events[5].metadata["streamed"] is True

    # Ensure kg_query_stream has been called with global_config + correct components
    assert "global_config" in captured_kwargs
    assert "hashing_kv" in captured_kwargs
    assert "full_docs_db" in captured_kwargs


@pytest.mark.asyncio
async def test_run_emits_error_on_legacy_exception(monkeypatch):
    async def broken_stream(query, **kwargs):
        yield json.dumps({"type": "thinking", "step": {}}) + "\n"
        raise RuntimeError("boom")

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", broken_stream)

    adapter = LegacyPipelineAdapter()
    ctx = _ctx_with_resources(_make_resources())

    events = []
    async for ev in adapter.run(PipelineRequest(query="x"), PipelineConfig(), ctx):
        events.append(ev)

    assert isinstance(events[0], Started)
    assert isinstance(events[-1], Error)
    assert "boom" in events[-1].message
    assert events[-1].code == "legacy_exception"


@pytest.mark.asyncio
async def test_run_emits_error_when_no_resources():
    """No resources['legacy'] and no rag_resolver: Explicit error."""
    adapter = LegacyPipelineAdapter()
    ctx = PipelineContext(trace_id="t")  # resources vazio

    events = []
    async for ev in adapter.run(PipelineRequest(query="x"), PipelineConfig(), ctx):
        events.append(ev)

    assert len(events) == 2
    assert isinstance(events[0], Started)
    assert isinstance(events[1], Error)
    assert events[1].code == "config_error"
    assert "context.resources" in events[1].message


@pytest.mark.asyncio
async def test_run_respects_cancel_token(monkeypatch):
    """Cancel mid-stream to broadcast, closes with Error(cancelled)."""

    async def slow_stream(query, **kwargs):
        for i in range(5):
            yield json.dumps({"type": "token", "content": f"tok{i}"}) + "\n"

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", slow_stream)

    adapter = LegacyPipelineAdapter()
    ctx = _ctx_with_resources(_make_resources())

    events = []
    async for ev in adapter.run(PipelineRequest(query="x"), PipelineConfig(), ctx):
        events.append(ev)
        if len(events) == 2:  # after Started + 1st TokenDelta
            ctx.cancel_token.set()

    assert isinstance(events[-1], Error)
    assert events[-1].code == "cancelled"


# ============================================================================
# Auto-register in import package
# ============================================================================
def test_legacy_adapter_auto_registered_via_package_import():
    """gpt-5.5 finding MEDIUM#5: importar pathyderm.pipelines deve auto-registrar."""
    import importlib

    from pathyderm.pipelines import registry as reg_mod

    reg_mod._REGISTRY.clear()

    # Legacy_adapter Reload fires register_pipeline side-effect().
    # Reload from package __init__is not enough because legacy_adapter is already in
    # sys.modules and `from . import legacy_adapter` turns into no-op.
    import pathyderm.pipelines.legacy_adapter as legacy_mod

    importlib.reload(legacy_mod)

    from pathyderm.pipelines import get_pipeline, list_pipelines
    from pathyderm.pipelines.registry import MODE_LEGACY

    assert MODE_LEGACY in list_pipelines()
    assert get_pipeline(MODE_LEGACY).name == "legacy"

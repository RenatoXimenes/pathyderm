"""Tests do legacy_bridge — wire chats/routes.py → pipeline registry.

Ensures that `kg_query_stream_via_registry` (called when flag
`PATHYDERM_USE_NEW_PIPELINE=1`) yields NDJSON identical to the legacy path
direct, EXCETO Started/Final lifecycle internal (filtered).
"""

from __future__ import annotations

import json

import pytest

from pathyderm.api.features.chats.legacy_bridge import kg_query_stream_via_registry


class _FakeRag:
    """Minimum necessary for adapter._build_stream_kwargs not to crash."""

    def __init__(self):
        self.global_config = {}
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


@pytest.mark.asyncio
async def test_bridge_yields_ndjson_strings(monkeypatch):
    """Bridge yields NDJSON (UTF-8, \\n betraying) — format equal to legacy."""

    async def fake_kg_query_stream(query, **kwargs):
        yield json.dumps({"type": "thinking", "step": {"id": "x"}}) + "\n"
        yield json.dumps({"type": "context", "data": [{"document_id": "d1"}]}) + "\n"
        yield json.dumps({"type": "token", "content": "olá"}) + "\n"

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    chunks = []
    async for line in kg_query_stream_via_registry(
        "qual a pergunta?",
        rag=_FakeRag(),
        history_messages=[],
        global_config={"llm_model_func": "fn"},
        q_kwargs={"mode": "hybrid", "top_k": 10},
        trace_id="t-test",
    ):
        chunks.append(line)

    # Each line must end in \n and be valid JSON
    for line in chunks:
        assert line.endswith("\n")
        json.loads(line.rstrip("\n"))


@pytest.mark.asyncio
async def test_bridge_filters_started_and_final(monkeypatch):
    """Pipeline contract Started/Final DO NOT enter the wire — only legacy events."""

    async def fake_kg_query_stream(query, **kwargs):
        yield json.dumps({"type": "token", "content": "x"}) + "\n"

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    chunks = []
    async for line in kg_query_stream_via_registry(
        "x",
        rag=_FakeRag(),
        history_messages=[],
        global_config={},
        q_kwargs={},
    ):
        chunks.append(line)

    # Only 1 event expected: the token. Started + Final filtered.
    types_emitted = [json.loads(line.rstrip("\n"))["type"] for line in chunks]
    assert "v2_started" not in types_emitted
    assert "v2_final" not in types_emitted
    assert types_emitted == ["token"]


@pytest.mark.asyncio
async def test_bridge_preserves_legacy_event_shape(monkeypatch):
    """Event shape post-bridge should hit byte-a-byte with direct legacy."""
    legacy_events = [
        json.dumps(
            {"type": "thinking", "step": {"id": "rewrite", "label": "x"}}, ensure_ascii=False
        )
        + "\n",
        json.dumps({"type": "context", "data": [{"id": "c1", "score": 0.9}]}, ensure_ascii=False)
        + "\n",
        json.dumps({"type": "meta", "data": {"latency_ms": 120}}, ensure_ascii=False) + "\n",
        json.dumps({"type": "token", "content": "olá café ñ"}, ensure_ascii=False) + "\n",
        json.dumps({"type": "reasoning", "content": "thinking..."}, ensure_ascii=False) + "\n",
    ]

    async def fake_kg_query_stream(query, **kwargs):
        for ev in legacy_events:
            yield ev

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    bridge_output = []
    async for line in kg_query_stream_via_registry(
        "x",
        rag=_FakeRag(),
        history_messages=[],
        global_config={},
        q_kwargs={},
    ):
        bridge_output.append(line)

    # Same quantity (except filtered Started/Final)
    assert len(bridge_output) == len(legacy_events)

    # Every event hits byte-a-byte
    for original, bridged in zip(legacy_events, bridge_output, strict=False):
        # Parse and re-serialize ensures normalization (key order may vary)
        assert json.loads(original.rstrip("\n")) == json.loads(bridged.rstrip("\n"))


@pytest.mark.asyncio
async def test_bridge_preserves_utf8(monkeypatch):
    """ensure_ascii=False maintained by bridge — does not break acentos/emoji."""

    async def fake_kg_query_stream(query, **kwargs):
        yield (
            json.dumps({"type": "token", "content": "ação café ñ ü 🎉"}, ensure_ascii=False) + "\n"
        )

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    out = []
    async for line in kg_query_stream_via_registry(
        "x",
        rag=_FakeRag(),
        history_messages=[],
        global_config={},
        q_kwargs={},
    ):
        out.append(line)

    line = out[0]
    assert "ação" in line
    assert "🎉" in line
    assert "\\u" not in line  # NOT ESCAPE


@pytest.mark.asyncio
async def test_bridge_propagates_legacy_error(monkeypatch):
    """Exception no kg_query_stream → bridge yellows error event (not crasha)."""

    async def broken_stream(query, **kwargs):
        yield json.dumps({"type": "thinking", "step": {}}) + "\n"
        raise RuntimeError("provider down")

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", broken_stream)

    out = []
    async for line in kg_query_stream_via_registry(
        "x",
        rag=_FakeRag(),
        history_messages=[],
        global_config={},
        q_kwargs={},
    ):
        out.append(line)

    # Last should be error event with exception message
    last_payload = json.loads(out[-1].rstrip("\n"))
    assert last_payload["type"] == "error"
    assert "provider down" in last_payload["content"]


@pytest.mark.asyncio
async def test_bridge_passes_q_kwargs_to_query_param(monkeypatch):
    """q_kwargs (top_k, document_ids, budgets) chegam no QueryParam do legacy."""
    captured = {}

    async def fake_kg_query_stream(query, **kwargs):
        captured.update(kwargs)
        yield json.dumps({"type": "token", "content": ""}) + "\n"

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    async for _ in kg_query_stream_via_registry(
        "x",
        rag=_FakeRag(),
        history_messages=[{"role": "user", "content": "antes"}],
        global_config={"llm_model_func": "fn"},
        q_kwargs={
            "mode": "hybrid",
            "top_k": 25,
            "document_ids": ["d1"],
            "max_token_for_text_unit": 4000,
        },
    ):
        pass

    qp = captured["query_param"]
    assert qp.top_k == 25
    assert qp.document_ids == ["d1"]
    assert qp.max_token_for_text_unit == 4000
    assert qp.history_messages == [{"role": "user", "content": "antes"}]


@pytest.mark.asyncio
async def test_bridge_passes_hashing_kv_and_full_docs(monkeypatch):
    """Bridge preserva hashing_kv + full_docs_db + chunks_vdb (HIGH#2)."""
    captured = {}

    async def fake_kg_query_stream(query, **kwargs):
        captured.update(kwargs)
        yield json.dumps({"type": "token", "content": ""}) + "\n"

    monkeypatch.setattr("pathyderm.streaming.stream.kg_query_stream", fake_kg_query_stream)

    async for _ in kg_query_stream_via_registry(
        "x",
        rag=_FakeRag(),
        history_messages=[],
        global_config={},
        q_kwargs={},
    ):
        pass

    assert captured["hashing_kv"] == "cache"
    assert captured["full_docs_db"] == "fd"
    assert captured["chunks_vdb"] == "cv"
    assert captured["global_config"] == {}  # passado direto

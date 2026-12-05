"""Streaming/codecs tests — round-trip Event ↔ legacy dict."""

from __future__ import annotations

import json

from pathyderm.streaming.codecs import (
    from_legacy_dict,
    from_legacy_ndjson_line,
    to_legacy_dict,
    to_ndjson_line,
)
from pathyderm.streaming.events import (
    CitationValidated,
    Error,
    Evidence,
    Final,
    RawEvent,
    Retrieved,
    Started,
    Status,
    Thinking,
    TokenDelta,
    ToolCallFinished,
    ToolCallStarted,
)


# ============================================================================
# Legacy events: exact round-trip (preserved fields)
# ============================================================================
def test_thinking_roundtrip():
    step = {"id": "rewrite", "label": "Reescrevendo", "status": "running"}
    event = Thinking(step=step)
    d = to_legacy_dict(event)
    assert d == {"type": "thinking", "step": step}
    assert from_legacy_dict(d) == event


def test_status_meta_roundtrip():
    info = {"latency_ms": 120, "chunks": 5}
    event = Status(retrieval_info=info)
    d = to_legacy_dict(event)
    assert d == {"type": "meta", "data": info}
    assert from_legacy_dict(d) == event


def test_retrieved_context_roundtrip():
    items = [{"document_id": "doc-1", "snippet": "..."}]
    event = Retrieved(source_items=items)
    d = to_legacy_dict(event)
    assert d == {"type": "context", "data": items}
    assert from_legacy_dict(d) == event


def test_token_delta_roundtrip():
    event = TokenDelta(content="olá ", reasoning=False)
    d = to_legacy_dict(event)
    assert d == {"type": "token", "content": "olá "}
    assert from_legacy_dict(d) == event


def test_token_delta_reasoning_uses_reasoning_type():
    event = TokenDelta(content="thinking...", reasoning=True)
    d = to_legacy_dict(event)
    assert d == {"type": "reasoning", "content": "thinking..."}
    assert from_legacy_dict(d) == event


def test_error_roundtrip():
    event = Error(message="boom", code="provider_down", metadata={"x": 1})
    d = to_legacy_dict(event)
    assert d["type"] == "error"
    # Legacy compat: emit `content` (legated thus issues in stream.py:282) + `message`
    assert d["content"] == "boom"
    assert d["message"] == "boom"
    assert d["code"] == "provider_down"
    assert d["metadata"] == {"x": 1}
    assert from_legacy_dict(d) == event


def test_error_minimal_roundtrip():
    event = Error(message="x")
    d = to_legacy_dict(event)
    # Always issues content+message; code/metadata omitted when empty
    assert d == {"type": "error", "content": "x", "message": "x"}
    assert from_legacy_dict(d) == Error(message="x", code=None, metadata={})


def test_error_from_legacy_content_only():
    """Legacy issues only `content` (stream.py:282) — codec preserves message."""
    payload = {"type": "error", "content": "provider down"}
    event = from_legacy_dict(payload)
    assert isinstance(event, Error)
    assert event.message == "provider down"


def test_citation_fix_roundtrip():
    """CitationFix of the citefix_pipeline.py legacy."""
    from pathyderm.streaming.events import CitationFix

    event = CitationFix(fixed_text="Texto corrigido", diff={"removed": ["E5"]})
    d = to_legacy_dict(event)
    assert d["type"] == "citation_fix"
    assert d["fixed_text"] == "Texto corrigido"
    assert d["diff"] == {"removed": ["E5"]}
    assert from_legacy_dict(d) == event


# ============================================================================
# New events (v2_*) — current frontend ignores
# ============================================================================
def test_started_uses_v2_prefix():
    event = Started(pipeline_name="pathrag", trace_id="abc")
    d = to_legacy_dict(event)
    assert d["type"] == "v2_started"
    assert d["pipeline"] == "pathrag"
    assert d["trace_id"] == "abc"


def test_evidence_uses_v2_prefix():
    chunks = [{"text": "x", "chunk_id": "c1"}]
    event = Evidence(chunks=chunks, rerank_method="cross_encoder")
    d = to_legacy_dict(event)
    assert d["type"] == "v2_evidence"
    assert d["chunks"] == chunks
    assert d["rerank_method"] == "cross_encoder"


def test_tool_call_started():
    event = ToolCallStarted(tool_name="vector_search", tool_call_id="t1", arguments={"q": "x"})
    d = to_legacy_dict(event)
    assert d["type"] == "v2_tool_call_started"
    assert d["tool_name"] == "vector_search"


def test_tool_call_finished_with_error():
    event = ToolCallFinished(
        tool_name="vector_search",
        tool_call_id="t1",
        result=None,
        error="timeout",
    )
    d = to_legacy_dict(event)
    assert d["type"] == "v2_tool_call_finished"
    assert d["error"] == "timeout"


def test_citation_validated():
    event = CitationValidated(valid_count=3, invalid_count=1, issues=["E5: fora do pack"])
    d = to_legacy_dict(event)
    assert d["type"] == "v2_citation_validated"
    assert d["valid_count"] == 3
    assert d["invalid_count"] == 1


def test_final_with_usage():
    event = Final(
        answer="resposta",
        citations=[{"label": "[E0]"}],
        usage={"total_tokens": 200},
        metadata={"model": "x"},
    )
    d = to_legacy_dict(event)
    assert d["type"] == "v2_final"
    assert d["answer"] == "resposta"
    assert d["usage"] == {"total_tokens": 200}


# ============================================================================
# RawEvent: passthrough preserva payload
# ============================================================================
def test_raw_event_passthrough():
    payload = {"type": "weird_legacy_event", "extra_field": [1, 2]}
    event = RawEvent(payload=payload)
    d = to_legacy_dict(event)
    assert d == payload


def test_unknown_legacy_type_becomes_raw():
    payload = {"type": "totally_new_event", "foo": "bar"}
    event = from_legacy_dict(payload)
    assert isinstance(event, RawEvent)
    assert event.payload == payload


# ============================================================================
# NDJSON: complete serialization = json.dumps + \n (UTF-8 preserved)
# ============================================================================
def test_to_ndjson_line_format():
    event = TokenDelta(content="café")
    line = to_ndjson_line(event)
    assert line.endswith("\n")
    parsed = json.loads(line.rstrip("\n"))
    assert parsed == {"type": "token", "content": "café"}


def test_to_ndjson_line_preserves_utf8():
    """ensure_ascii=False: non-ASCII characters have NOT seen \\u escape."""
    event = TokenDelta(content="ação ñ ü")
    line = to_ndjson_line(event)
    assert "ação" in line
    assert "\\u" not in line  # He didn't escape


def test_from_legacy_ndjson_line():
    line = json.dumps({"type": "token", "content": "x"}) + "\n"
    event = from_legacy_ndjson_line(line)
    assert event == TokenDelta(content="x", reasoning=False)


# ============================================================================
# Defense: fields missing in payload legacy do not crash
# ============================================================================
def test_thinking_missing_step_defaults_empty():
    event = from_legacy_dict({"type": "thinking"})
    assert isinstance(event, Thinking)
    assert event.step == {}


def test_meta_missing_data_defaults_empty():
    event = from_legacy_dict({"type": "meta"})
    assert isinstance(event, Status)
    assert event.retrieval_info == {}


def test_context_with_non_list_data_falls_back_to_raw():
    """If 'date' is not a list, it turns RawEvent — preserves for debugging."""
    payload = {"type": "context", "data": "not a list"}
    event = from_legacy_dict(payload)
    assert isinstance(event, RawEvent)
    assert event.payload == payload


def test_token_missing_content_defaults_empty():
    event = from_legacy_dict({"type": "token"})
    assert event == TokenDelta(content="", reasoning=False)

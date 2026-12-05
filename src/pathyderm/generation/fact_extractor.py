"""
Fact triples extractor v2 — uses the new dispatcher (Pathyderm v5).

Substitui `pathyderm.ingestion.fact_triples.extractor.extract_fact_triples`
(legated, 102 lines, receives opaque `llm_func`).

Differences vs Legacy:
- Every call goes through `pathyderm.llm.dispatcher.dispatch(LLMRequest)`
- Auto Audit (latency, tokens, cost, status, trace_id, prompt_hash)
- No `llm_func` loose: provider/model solved via `fact_extraction_model` setting
- Heuristic sames of invalidation of degenerated triple (regex of subject/predicate)
"""

from __future__ import annotations

import json
import logging
import re

from pathyderm.llm import dispatch
from pathyderm.observability import current_trace_id, new_trace_id
from pathyderm.schemas.llm import LLMRequest, Message, MessageRole

logger = logging.getLogger(__name__)


_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)

INVALID_SUBJECT_PATTERNS = [
    re.compile(r"^\d{2}/\d{2}/\d{4}$"),
    re.compile(r"^v\.?\s*sa\.?$", re.IGNORECASE),
    re.compile(r"^[Oo]\s+autor$", re.IGNORECASE),
    re.compile(r"^[Oo]\s+requerido$", re.IGNORECASE),
]

INVALID_PREDICATE_PATTERNS = [
    re.compile(r"^valor_?\d+$", re.IGNORECASE),
    re.compile(r"^item_?\d+$", re.IGNORECASE),
    re.compile(r"^campo_?\d+$", re.IGNORECASE),
    re.compile(r"^coluna_?[a-z0-9]+$", re.IGNORECASE),
]


def _is_valid_triple(subject: str, predicate: str) -> bool:
    s_clean = subject.strip()
    p_clean = predicate.strip()
    for pat in INVALID_SUBJECT_PATTERNS:
        if pat.match(s_clean):
            return False
    for pat in INVALID_PREDICATE_PATTERNS:
        if pat.match(p_clean):
            return False
    return True


def _parse_triples(raw: str) -> list[tuple[str, str, str]]:
    """Parse JSON `{"triples": [[s,p,o], ...]}` tolerando markdown/prosa."""
    if not raw:
        return []

    match = _JSON_BLOCK_RE.search(raw)
    if not match:
        return []

    try:
        data = json.loads(match.group(0))
    except json.JSONDecodeError:
        return []

    raw_triples = data.get("triples", [])
    if not isinstance(raw_triples, list):
        return []

    cleaned: list[tuple[str, str, str]] = []
    for t in raw_triples:
        if not isinstance(t, (list, tuple)) or len(t) != 3:
            continue
        s, p, o = (str(x).strip() for x in t)
        if not s or not p or not o:
            continue
        if len(s) > 500 or len(o) > 500 or len(p) > 100:
            continue
        if not _is_valid_triple(s, p):
            continue
        cleaned.append((s, p, o))

    return cleaned


def _build_messages(chunk_text: str) -> list[Message]:
    from pathyderm.ingestion.fact_triples.prompt import FACT_TRIPLES_EXTRACTION

    return [
        Message(
            role=MessageRole.SYSTEM,
            content=(
                "You are a fact-triple extractor. Always respond with valid JSON "
                "containing the key 'triples' as a list of [subject, predicate, object]."
            ),
        ),
        Message(
            role=MessageRole.USER,
            content=FACT_TRIPLES_EXTRACTION.format(chunk_text=chunk_text),
        ),
    ]


async def extract_fact_triples(
    chunk_text: str,
    max_chars: int = 6000,
    trace_id: str | None = None,
    model_override: str | None = None,
) -> list[tuple[str, str, str]]:
    """Extract atomic triples (subject, predicate, object) from a chunk.

    Args:
        chunk_text: chunk text
        max_chars: Chunk truncation (default 6000 ~ 1500 tokens)
        trace_id: rastreabilidade
        model_override: specific model force (e.g. "openai:gpt-4o-mini")

    Returns:
        list[(subject, predicate, object)] — empty if LLM fails, invalid JSON,
        or all triples are invalid.

    Automatic Audit: each call emits `LLMAuditEvent` (role="fact_extraction",
    setting_used="fact_extraction_model").
    """
    if not chunk_text or not chunk_text.strip():
        return []

    truncated = chunk_text[:max_chars]

    request = LLMRequest(
        role="fact_extraction",
        setting_used="fact_extraction_model",
        messages=_build_messages(truncated),
        model_override=model_override,
        temperature=0.0,
        trace_id=trace_id or current_trace_id() or new_trace_id(),
        metadata={"chunk_length": str(len(chunk_text))},
    )

    try:
        response = await dispatch(request)
    except Exception as exc:
        logger.warning("fact_extractor: dispatch failed (%s)", exc)
        return []

    triples = _parse_triples(response.text or "")

    logger.info(
        "fact_extractor: chunk_len=%d → %d triples [%dms, %s tokens]",
        len(chunk_text),
        len(triples),
        response.latency_ms,
        (response.input_tokens or 0) + (response.output_tokens or 0),
    )

    return triples

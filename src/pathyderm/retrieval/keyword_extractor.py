"""
Keyword extractor v2 — uses the new dispatcher (Pathyderm v5).

Replaces `pathrag.core.engine.query.keyword_extractor.extract_keywords` with one
the dispatcher implementation.
- 3 fallback paths (kw_model dedicated → llm_func main → flag)
- `_PROVIDER_URLS` hardcoded
- `client` opaque passed between layers
- Api_key resolution in messy chain

The dispatcher provides:
- Every call goes through `pathrag.llm.dispatcher.dispatch(LLMRequest)`
- Provider/model resolution is the responsibility of `registry`
- Audit is automatic (latency, tokens, cost, status, trace_id, prompt_hash)
- No silent fallback: if model does not solve, raise ValueError explicit

This is the **first migrated site call**(PR 10 pilot). Pattern to replicate
on the other 20 pages of the legacy.
"""

from __future__ import annotations

import json
import logging
import re

from pathyderm.llm import dispatch
from pathyderm.observability import current_trace_id, new_trace_id
from pathyderm.schemas.llm import LLMRequest, Message, MessageRole

logger = logging.getLogger(__name__)


# Prompt template (even legacy, no semantic changes)
_PROMPT_TEMPLATE = """\
You are extracting keywords from the user's query for a hybrid retrieval system.

Return JSON with:
- "high_level_keywords": broader concepts/themes (3-5 items)
- "low_level_keywords": specific entities/terms (3-8 items)

Examples:
{examples}

Query language: {language}
Query: {query}

Respond with JSON only, no commentary.
"""


def _build_messages(query: str, examples: str, language: str) -> list[Message]:
    """Mount messages in OpenAI-like format."""
    prompt = _PROMPT_TEMPLATE.format(
        examples=examples or "(no examples available)",
        language=language,
        query=query,
    )
    return [
        Message(
            role=MessageRole.SYSTEM,
            content=("You are a precise keyword extraction tool. Always respond with valid JSON."),
        ),
        Message(role=MessageRole.USER, content=prompt),
    ]


def _parse_keywords(raw: str) -> tuple[list[str], list[str]]:
    """Extract (low_level, high_level) from JSON. Accept Markdown code fences."""
    if not raw:
        return [], []
    try:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            logger.warning("keyword_extractor: no JSON in LLM output")
            return [], []
        obj = json.loads(match.group(0))
        hl = [str(k).strip() for k in (obj.get("high_level_keywords") or []) if k]
        ll = [str(k).strip() for k in (obj.get("low_level_keywords") or []) if k]
        return ll, hl
    except json.JSONDecodeError as exc:
        logger.warning("keyword_extractor: JSON parse error: %s", exc)
        return [], []


async def extract_keywords(
    query: str,
    examples: str = "",
    language: str = "English",
    trace_id: str | None = None,
    model_override: str | None = None,
) -> tuple[str, str]:
    """Extract (low_level_keywords_csv, high_level_keywords_csv) from a query.

    Args:
        Query: User Query
        examples: few-shot examples (optional)
        language: Query language (default English)
        trace_id: traceability (comes from request context; if None, generates new)

    Returns:
        (ll_csv, hl_csv): keywords like CSV strings. Ex: ("document, meeting", "work")

    Raises:
        ValueError: setting `keyword_extraction_model` does not resolve
        Exception: provider errors are re-raised (but audit is saved)

    Automatic Audit: each call emits `LLMAuditEvent` (role="keyword_extraction",
    setting_used="keyword_extraction_model").
    """
    if not query or not query.strip():
        return "", ""

    request = LLMRequest(
        role="keyword_extraction",
        setting_used="keyword_extraction_model",
        messages=_build_messages(query, examples, language),
        model_override=model_override,
        temperature=0.0,
        trace_id=trace_id or current_trace_id() or new_trace_id(),
        metadata={"query_length": str(len(query))},
    )

    response = await dispatch(request)

    ll_list, hl_list = _parse_keywords(response.text or "")

    preview = query[:50] + ("…" if len(query) > 50 else "")
    if ll_list or hl_list:
        logger.info(
            "keyword_extractor: '%s' → ll=%s hl=%s [%dms, %s tokens]",
            preview,
            ll_list,
            hl_list,
            response.latency_ms,
            (response.input_tokens or 0) + (response.output_tokens or 0),
        )
    else:
        logger.warning(
            "keyword_extractor: '%s' returned no keywords. Raw: %r",
            preview,
            (response.text or "")[:200],
        )

    return ", ".join(ll_list), ", ".join(hl_list)

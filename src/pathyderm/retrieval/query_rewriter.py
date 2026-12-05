"""
Query rewriter v2 — uses the new dispatcher (Pathyderm v5).

Rewrite follow-up queries by resolving pronouns/references using history.

Example:
  History: "Who is the person mentioned?" → "The person mentioned is Mary..."
  Query: "What else do you know about her?"
  Rewrite: "What additional information is there about Mary?"

Replaces `pathrag.core.engine.query.query_rewriter` (legacy, 284 lines).
"""

from __future__ import annotations

import json
import logging
import re

from pathyderm.llm import dispatch
from pathyderm.observability import current_trace_id, new_trace_id
from pathyderm.schemas.llm import LLMRequest, Message, MessageRole

logger = logging.getLogger(__name__)


# Patterns for multi-intent queries that benefit from decomposition (MA-RAG)
_COMPLEX_QUERY_PATTERNS = re.compile(
    r"\b(versus|vs\.|vs\b|compara|comparação|comparar|"
    r"diferença|diferenças|qual a diferença|relacionado|relação|"
    r"prós e contras|vantagens e desvantagens)\b",
    re.IGNORECASE,
)


# Heuristics: pronouns and vague references that signal the need for rewrite
_AMBIGUOUS_PATTERNS = re.compile(
    r"\b(el[ea]s?|del[ea]s?|ness[ea]s?|aquel[ea]s?|dess[ea]s?|"
    r"est[ea]s?|iss[oa]|aquil[oa]|mesm[oa]s?|"
    r"it|them|they|he|she|his|her|this|that|those|these|"
    r"sobre isso|sobre aquilo|sobre el[ea]|"
    r"me fale mais|o que mais|conte mais|explique mais|detalhe mais|"
    r"e quanto|e sobre|e como|e quando|e onde)\b",
    re.IGNORECASE,
)


def _needs_rewriting(query: str, history_messages: list[dict]) -> bool:
    """Heuristics: Need contextual rewrite?"""
    if not history_messages:
        return False
    stripped = query.strip()
    if len(stripped.split()) <= 5:
        return True
    if _AMBIGUOUS_PATTERNS.search(stripped):
        return True
    return False


def _build_history_context(history_messages: list[dict], max_turns: int = 6) -> str:
    """Last N turns format for prompt."""
    recent = history_messages[-max_turns:]
    lines = []
    for msg in recent:
        role = msg.get("role", "user")
        content = msg.get("content", "") or ""
        if len(content) > 500:
            content = content[:500] + "..."
        prefix = "Usuário" if role == "user" else "Assistente"
        lines.append(f"{prefix}: {content}")
    return "\n".join(lines)


_REWRITE_PROMPT = """\
Given the conversation history below and the user's latest question, rephrase the question so that it is SELF-CONTAINED — no ambiguous pronouns and no implicit references.

RULES:
1. Replace ALL pronouns with proper names or explicit concepts from the history.
2. Keep the original intent.
3. If the question is already clear, return it unchanged.
4. Do NOT answer — only rephrase.
5. Return ONLY the rephrased question on a single line, nothing else.

History:
{history}

Latest question: {query}

Rewritten question:"""


async def rewrite_query_for_retrieval(
    query: str,
    history_messages: list[dict],
    trace_id: str | None = None,
) -> str:
    """Rewrite follow-up query by resolving pronouns/references.

    Args:
        Query: current user query
        history_messages: history list [{role, content}]
        trace_id: traceability

    Returns:
        Rewritten query (or the original if no rewrite is needed or it fails).

    Raises:
        Does not raise. On error, returns the original (graceful fallback) and
        logs a warning. Provider errors are audited (status=error) but not
        propagated here (a rewrite failure should not bring down the whole query).
    """
    if not _needs_rewriting(query, history_messages):
        return query

    history_context = _build_history_context(history_messages)
    if not history_context.strip():
        return query

    prompt = _REWRITE_PROMPT.format(history=history_context, query=query)

    request = LLMRequest(
        role="query_rewrite",
        setting_used="query_rewrite_model",
        messages=[
            Message(
                role=MessageRole.SYSTEM,
                content=(
                    "You are a query rewriter. Resolve pronouns and implicit "
                    "references using conversation history. Return only the rewritten query."
                ),
            ),
            Message(role=MessageRole.USER, content=prompt),
        ],
        temperature=0.0,
        max_tokens=200,
        trace_id=trace_id or current_trace_id() or new_trace_id(),
        metadata={"history_turns": str(len(history_messages))},
    )

    try:
        response = await dispatch(request)
    except Exception as exc:
        logger.warning("query_rewriter: dispatch failed (%s); using original query", exc)
        return query

    rewritten = (response.text or "").strip()

    # Sanity: if empty or suspiciously the same, keep the original
    if not rewritten or rewritten == query.strip():
        return query

    # Remove the "Rewritten question:" prefix if the LLM echoes it (the Portuguese
    # form is still accepted for backward compatibility)
    rewritten = re.sub(
        r"^((?:Rewritten question|Pergunta reformulada):\s*)", "", rewritten, flags=re.IGNORECASE
    )
    # Just take the first line (prompt rule 5)
    rewritten = rewritten.split("\n")[0].strip()

    if rewritten and rewritten != query.strip():
        logger.info(
            "query_rewriter: '%s' → '%s' [%dms, %s tokens]",
            query[:50],
            rewritten[:80],
            response.latency_ms,
            (response.input_tokens or 0) + (response.output_tokens or 0),
        )
        return rewritten

    return query


_DECOMPOSE_PROMPT = """\
Given the user's complex question, decompose it into 2 or at most 3 \
simple, direct and focused queries.
This will help our vector search engine find the exact passages for each \
element so that we can then compare them.

RULES:
1. Return ONLY a valid JSON array containing the queries. Each query must be a string.
2. Each sub-query must focus on ONLY ONE subject of the sentence (e.g.: if "Compare the profit of X and Y", generate ["Profit of X", "Profit of Y"]).
3. Do not add markdown beyond the JSON quotes or brackets.
4. Keep the loose connectives or the temporal context in each sub-query (e.g. "Profit of X in 2023").

User question: {query}

JSON Array:"""


def _needs_decomposing(query: str) -> bool:
    """Heuristics: complex enough to decompose?"""
    stripped = query.strip()
    word_count = len(stripped.split())
    if word_count < 4:
        return False
    if _COMPLEX_QUERY_PATTERNS.search(stripped):
        return True
    if " e " in stripped.lower() and word_count > 5:
        return True
    return False


def _parse_decomposed(raw: str) -> list[str]:
    """Extract JSON array from output queries. Accept Markdown code fences."""
    if not raw:
        return []
    cleaned = raw.replace("```json", "").replace("```", "").strip()
    try:
        match = re.search(r"\[.*\]", cleaned, re.DOTALL)
        if not match:
            return []
        queries = json.loads(match.group(0))
        if not isinstance(queries, list):
            return []
        return [str(q).strip() for q in queries[:3] if q]
    except json.JSONDecodeError:
        return []


async def decompose_query_for_retrieval(
    query: str,
    trace_id: str | None = None,
    model_override: str | None = None,
) -> list[str]:
    """Decomposes multi-intent query in 2-3 focused sub-queries (MA-RAG).

    Returns `[query]` if:
    - very short or no signs of complexity
    - dispatcher fail (audit registers error but does not propagate here)
    - JSON parsing fails

    Automatic Audit: Each call emits `LLMAuditEvent` (role="query_decompose").
    """
    if not _needs_decomposing(query):
        return [query]

    request = LLMRequest(
        role="query_decompose",
        setting_used="query_rewrite_model",
        messages=[
            Message(
                role=MessageRole.SYSTEM,
                content=(
                    "You decompose multi-intent user queries into focused sub-queries. "
                    "Always return a JSON array of strings. No commentary."
                ),
            ),
            Message(
                role=MessageRole.USER,
                content=_DECOMPOSE_PROMPT.format(query=query),
            ),
        ],
        model_override=model_override,
        temperature=0.0,
        max_tokens=300,
        trace_id=trace_id or current_trace_id() or new_trace_id(),
        metadata={"query_length": str(len(query))},
    )

    try:
        response = await dispatch(request)
    except Exception as exc:
        logger.warning("query_decompose: dispatch failed (%s); using original", exc)
        return [query]

    queries = _parse_decomposed(response.text or "")
    if not queries:
        return [query]

    logger.info(
        "query_decompose: '%s' → %s [%dms]",
        query[:60],
        queries,
        response.latency_ms,
    )
    return queries

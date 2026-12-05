"""
Query Decomposition for Multi-hop QA (Week 2, multi-hop fix).

Principle: for multi-hop questions, do N searches (one per sub-question)
instead of 1 search + smart prompt. Late expansion + SPARQL CoT prompt
do not solve the case where the hop-2 evidence only appears via an
intermediate entity discovered on hop-1.

Inspired by:
- HopRAG (arXiv:2502.12442): retrieve-reason-prune mechanism
- ARE — Atomic fact decomposition (arXiv:2410.16708)
- AFEV — Adaptive Atomic Fact Verification

Pipeline:
  1. detect_multihop(query) — generic heuristic
  2. If multi-hop: decompose_query() → N sub-questions via 1 LLM call
  3. iterative_retrieve() — for each sub-question, retrieve, merge
  4. Returns deduped chunks, keeping relevance order

Restrictions:
- detector should be CHEAP (regex/heuristic, no LLM call per question)
- decomposer costs +1 LLM call ONLY when the heuristic fires
- retrieval_func receives sub-question as string and returns list[chunk_dict]
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from typing import Any

from pathyderm.lib.utils import logger

# ── Heuristic detector (no LLM) ──────────────────────────────────────────

# Generic named entity: capitalized word + (capitalized word)*
_NAMED_ENTITY_RE = re.compile(
    r"\b[A-ZÀ-Þ][a-zà-ÿ]+(?:\s+(?:de|da|do|dos|das|e)?\s*[A-ZÀ-Þ][a-zà-ÿ]+)+\b"
)

# Conjunctions/comparatives indicating a relationship between 2+ facts
_COMPARATIVE_TOKENS = re.compile(
    r"\b(?:antes|depois|após|entre|comparada|comparado|diferença|relação|"
    r"mesmo|mesma|ambos|ambas|conjunto|junto|cada|todos|todas|"
    r"qual.*entre|quanto.*tempo|relacione|consolid)\b",
    re.IGNORECASE,
)

# Double Question Markers
_MULTI_QUESTION_MARKERS = re.compile(
    r"\b(?:e\s+(?:qual|quem|quando|como|onde|por\s+que|porque|quanto)|"
    r"e\s+também|além\s+disso|além\s+de)\b",
    re.IGNORECASE,
)


def detect_multihop(query: str) -> tuple[bool, dict]:
    """
    Heuristic detector (zero LLM call). Returns (is_multihop, signals).

    Signals that fire multi-hop:
      - ≥2 distinct named entities
      - Comparative/temporal conjunction between facts
      - Double question marker ("and which...", "and also...")
      - Question explicitly asks for consolidation ("relate", "what difference")

    It does not try to classify the type of question — it only decides if it is worth decomposing.
    """
    if not query or not query.strip():
        return False, {"reason": "empty"}

    entities = _NAMED_ENTITY_RE.findall(query)
    distinct_entities = len({e.strip().lower() for e in entities})

    has_comparative = bool(_COMPARATIVE_TOKENS.search(query))
    has_multi_q = bool(_MULTI_QUESTION_MARKERS.search(query))

    signals = {
        "distinct_entities": distinct_entities,
        "has_comparative": has_comparative,
        "has_multi_question": has_multi_q,
        "query_length": len(query),
    }

    is_multi = (
        distinct_entities >= 2
        or has_comparative
        or has_multi_q
        or len(query) > 250  # very long questions tend to be multi-hop
    )
    signals["decision"] = "multi_hop" if is_multi else "single_hop"
    return is_multi, signals


# ── Decomposer LLM-based ───────────────────────────────────────────────────

DECOMPOSE_PROMPT = """You decompose complex questions into independent \
sub-questions for RAG retrieval.

RULES:
- Decompose into AT MOST 3 sub-questions.
- Each sub-question must be self-contained (do not use "he/she" without a referent).
- Each sub-question must be answerable by retrieving 1-2 chunks.
- If the original question is already simple (single-hop), return only it.
- Do NOT interpret the question. Only split it into sub-questions.
- Return strict JSON: {{"sub_questions": ["...", "..."]}}

EXAMPLES:

Question: "Who is the engineer Guilherme and do Tatiane work for the same company?"
Output: {{"sub_questions": ["Who is the engineer Guilherme?", "Where does Tatiane work?", "Where does Guilherme work?"]}}

Question: "What is João's role and when was he hired?"
Output: {{"sub_questions": ["What is João's role?", "When was João hired?"]}}

Question: "What is the applicant's document?"
Output: {{"sub_questions": ["What is the applicant's document?"]}}

CURRENT QUESTION:
{query}

Output (JSON only):"""


async def decompose_query(
    query: str,
    llm_func: Callable[..., Awaitable[str]],
    max_sub_questions: int = 3,
) -> list[str]:
    """
    +1 LLM call to decompose. Returns sub-question list (≥1, ≤max).
    If decomposition fails, it returns [query] (single-hop fallback).
    """
    try:
        prompt = DECOMPOSE_PROMPT.format(query=query)
        result = await llm_func(prompt, system_prompt=None, stream=False)
        if not isinstance(result, str):
            logger.warning(f"[QueryDecomp] LLM returned unexpected type: {type(result)}")
            return [query]

        # Try to parse JSON; accept JSON wrapped in ``` fences or extra text
        json_match = re.search(
            r"\{[^{}]*\"sub_questions\"\s*:\s*\[.*?\][^{}]*\}", result, re.DOTALL
        )
        if not json_match:
            logger.warning(f"[QueryDecomp] no JSON found in response: {result[:200]}")
            return [query]

        parsed = json.loads(json_match.group(0))
        sub_qs = parsed.get("sub_questions") or []
        if not isinstance(sub_qs, list):
            return [query]
        # Sanitize
        sub_qs = [str(s).strip() for s in sub_qs if s and str(s).strip()]
        sub_qs = sub_qs[:max_sub_questions]
        if not sub_qs:
            return [query]
        return sub_qs
    except Exception as e:
        logger.warning(f"[QueryDecomp] failed (non-fatal): {type(e).__name__}: {e}")
        return [query]


# ── Iterative retrieve + dedup ─────────────────────────────────────────────


def _ensure_chunk_id(chunk: dict) -> str | None:
    return chunk.get("chunk_id") or chunk.get("source_chunk_id") or chunk.get("id")


async def iterative_retrieve(
    query: str,
    retriever_func: Callable[[str], Awaitable[list[dict]]],
    llm_func: Callable[..., Awaitable[str]] | None = None,
    decomposer: Callable[[str, Any], Awaitable[list[str]]] | None = None,
    enable: bool = True,
    max_sub_questions: int = 3,
) -> tuple[list[dict], dict]:
    """
    Pipeline:
      1. Heuristics decides to decompose.
      2. If yes, decompose_query (1 LLM call) + retrieve per sub-question.
      3. Fuse candidates (RRF by rank, deduplicated by chunk_id).

    Returns:
      - chunks_fused (deduplicated list in order of aggregate relevance)
      - report (dict with metrics)
    """
    report: dict[str, Any] = {
        "decomposition_applied": False,
        "sub_questions_count": 1,
        "sub_questions": [query],
    }

    if not enable:
        chunks = await retriever_func(query)
        return chunks, report

    is_multi, signals = detect_multihop(query)
    report["multihop_signals"] = signals

    if not is_multi or llm_func is None:
        chunks = await retriever_func(query)
        return chunks, report

    decomp = decomposer or decompose_query
    sub_questions = await decomp(query, llm_func, max_sub_questions=max_sub_questions)
    report["sub_questions"] = sub_questions
    report["sub_questions_count"] = len(sub_questions)
    report["decomposition_applied"] = len(sub_questions) > 1

    if len(sub_questions) == 1:
        chunks = await retriever_func(sub_questions[0])
        return chunks, report

    # Retrieve per sub-question — include the original query as one of the passes
    queries_to_run = [query] + sub_questions
    # Dedup by string (some sub-Qs may be ~equal to the original)
    seen_q = set()
    unique_qs = []
    for q in queries_to_run:
        if q.strip().lower() not in seen_q:
            seen_q.add(q.strip().lower())
            unique_qs.append(q)

    all_results: list[list[dict]] = []
    import asyncio

    tasks = [retriever_func(q) for q in unique_qs]
    try:
        all_results = await asyncio.gather(*tasks, return_exceptions=True)
    except Exception as e:
        logger.warning(f"[IterativeRetrieve] gather failed: {type(e).__name__}: {e}")
        # Fallback: retrieve only with the original
        chunks = await retriever_func(query)
        report["fallback_reason"] = str(e)
        return chunks, report

    # RRF (Reciprocal Rank Fusion, k=60) per chunk_id
    rrf_k = 60
    scores: dict[str, float] = {}
    by_id: dict[str, dict] = {}
    failures = 0

    for ranked in all_results:
        if isinstance(ranked, Exception):
            failures += 1
            continue
        if not ranked:
            continue
        for rank, chunk in enumerate(ranked):
            cid = _ensure_chunk_id(chunk)
            if not cid:
                continue
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (rrf_k + rank + 1)
            if cid not in by_id:
                by_id[cid] = chunk
            else:
                # Merge _saliency_score if it comes from different channels
                existing = by_id[cid]
                if "_saliency_score" not in existing and "_saliency_score" in chunk:
                    existing["_saliency_score"] = chunk["_saliency_score"]

    fused = sorted(
        by_id.values(),
        key=lambda c: scores.get(_ensure_chunk_id(c) or "", 0.0),
        reverse=True,
    )

    report["rrf_failures"] = failures
    report["unique_chunks_after_rrf"] = len(fused)

    if not fused:
        # Everything failed; fall back to a single retrieve
        chunks = await retriever_func(query)
        return chunks, report

    return fused, report


__all__ = [
    "decompose_query",
    "detect_multihop",
    "iterative_retrieve",
]

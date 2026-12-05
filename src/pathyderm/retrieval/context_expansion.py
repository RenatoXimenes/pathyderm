"""
Late Parent/Sibling Expansion (Semana 1, fix P4).

Principle: for the recovered top-N Chunks, always expand with
siblings (chunk-1, Chunk+1 of the same parent_doc) and Chunk parent when
exist. Reschedule by similarity to query. Truncate by token budget.

There is no "binary orphan" detector — let the ranking decide, avoiding
false positives in legitimate short chunks (signature, menu, dispatch).

Inspirado em:
- KohakuRAG (arXiv:2603.07612, Mar/2026): hierarchical document indexing
- Anthropic Contextual Retrieval (Set/2024): -67% retrieval errors

Solves cases like TestRun 41:
  Doc-2629::p1:c2 (52 chars) has only "Edzel Mestrinho Ximenes Advisor"
  Doc-2629::p1:c0 (569 chars) has "Regional Unit 22"
  Question requires joining c0 + c2. No expansion, BM25 brings only c2 isolated.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from pathyderm.lib.utils import logger

_CHUNK_ID_RE = re.compile(r"^(?P<parent>doc-\d+)::p(?P<page>\d+)::c(?P<idx>\d+)$")


def _parse_chunk_id(chunk_id: str) -> dict | None:
    """Decomposes chunk_id 'doc-NNNN::pX::cY' in parts; None if not married."""
    if not chunk_id:
        return None
    m = _CHUNK_ID_RE.match(chunk_id)
    if not m:
        return None
    return {
        "parent": m.group("parent"),
        "page": int(m.group("page")),
        "idx": int(m.group("idx")),
    }


def _sibling_ids(chunk_id: str, window: int = 1) -> list[str]:
    """Generates neighboring chunk IDs: c-1 and c+1 (even parent, same page)."""
    parsed = _parse_chunk_id(chunk_id)
    if not parsed:
        return []
    siblings = []
    for delta in range(-window, window + 1):
        if delta == 0:
            continue
        new_idx = parsed["idx"] + delta
        if new_idx < 0:
            continue
        siblings.append(f"{parsed['parent']}::p{parsed['page']}::c{new_idx}")
    return siblings


def _parent_id(chunk_id: str) -> str | None:
    """Returns the parent document ID (without ::pX::cY)."""
    parsed = _parse_chunk_id(chunk_id)
    if not parsed:
        return None
    return parsed["parent"]


def _ensure_chunk_id(chunk: dict) -> str | None:
    return chunk.get("chunk_id") or chunk.get("source_chunk_id") or chunk.get("id")


def _cosine(a, b) -> float:
    """Similarity cosine between 2 vectors. Accepts listas/np.arrays."""
    import numpy as np

    a_arr = np.asarray(a, dtype=float)
    b_arr = np.asarray(b, dtype=float)
    n_a = np.linalg.norm(a_arr)
    n_b = np.linalg.norm(b_arr)
    if n_a == 0 or n_b == 0:
        return 0.0
    return float(np.dot(a_arr, b_arr) / (n_a * n_b))


def _content_tokens_estimate(content: str) -> int:
    """Quick estimate of tokens (1 token"""
    return max(1, len(content) // 4)


async def expand_top_chunks_with_neighbors(
    chunks: list[dict],
    text_chunks_db: Any,
    expand_top_n: int = 10,
    sibling_window: int = 1,
    include_parent: bool = True,
) -> list[dict]:
    """
    For top-N Chunks, search siblings (c±1) and whole parent_doc.
    Adds to the pool without duplicate (by chunk_id).

    It does not change the order of the original chunks; it just adds expansions to the end.
    It's up to the caller to reschedule later.
    """
    if not chunks:
        return chunks

    seen_ids: set[str] = set()
    for c in chunks:
        cid = _ensure_chunk_id(c)
        if cid:
            seen_ids.add(cid)

    expansion_ids: list[str] = []
    for chunk in chunks[:expand_top_n]:
        cid = _ensure_chunk_id(chunk)
        if not cid:
            continue
        for sib_id in _sibling_ids(cid, window=sibling_window):
            if sib_id not in seen_ids:
                expansion_ids.append(sib_id)
                seen_ids.add(sib_id)
        if include_parent:
            parent_id = _parent_id(cid)
            if parent_id and parent_id not in seen_ids:
                expansion_ids.append(parent_id)
                seen_ids.add(parent_id)

    if not expansion_ids:
        return chunks

    try:
        fetched = await text_chunks_db.get_by_ids(expansion_ids)
    except Exception as e:
        logger.warning(f"[ContextExpansion] get_by_ids falhou (non-fatal): {type(e).__name__}: {e}")
        return chunks

    expanded = list(chunks)
    added = 0
    for cid, data in zip(expansion_ids, fetched):
        if not data:
            continue
        if not isinstance(data, dict):
            continue
        if not data.get("content"):
            continue
        new_chunk = dict(data)
        new_chunk["chunk_id"] = cid
        new_chunk["_expanded_from"] = "neighbor"
        expanded.append(new_chunk)
        added += 1

    if added > 0:
        logger.info(
            f"[ContextExpansion] expanded top-{expand_top_n} with {added} "
            f"neighbor/parent chunks (pool {len(chunks)} → {len(expanded)})"
        )
    return expanded


def _chunk_dedup_key(c: dict) -> tuple:
    """
    Dedup key that reflects the logical position of chunk.

    Some entities cross multiple pages, then `page_number`
    can be a list (e.g. [3, 10]). We convert any list into tuple
    to allow use as dict key / set member (lists are not hashable).
    """

    def _hashable(v):
        if isinstance(v, list):
            return tuple(v)
        if isinstance(v, dict):
            return tuple(sorted(v.items()))
        return v

    return (
        _hashable(c.get("chunk_id") or c.get("source_chunk_id") or c.get("id")),
        _hashable(c.get("document_id") or c.get("parent_doc_id")),
        _hashable(c.get("page_number") or (c.get("meta") or {}).get("page_number")),
        _hashable(c.get("start_line") or (c.get("meta") or {}).get("start_line")),
    )


async def expand_and_rerank(
    chunks: list[dict],
    query: str,
    text_chunks_db: Any,
    embedding_func: Callable | None = None,
    final_k: int = 20,
    expansion_budget_tokens: int = 32000,
    expand_top_n: int = 10,
    sibling_window: int = 1,
    include_parent: bool = True,
    max_total_tokens: int | None = None,
    expansion_extra_k: int = 8,
) -> list[dict]:
    """
    Late expansion CONTEXTUAL — not a re-ranker.

    Principles (corrected after post-mortem analysis of run 598):

    1. Preserve original ordering (BM25/graph/vector/RRF) — DO NOT reorder
       the entire pool by cosine querry↔chunk; this destroys the multi-channel
       signal and lose multi-hop evidence (chunk hop-2 with low cosine).

    2. First select the original FULL `final_k` tops, in order
       That's the main evidence.

    3. Add up to `expansion_extra_k` Chunks of siblings/parents HOW
       extra context, not as competitors. Final space = final_k + extras.

    4. Only apply global rerank if `_saliency_score` exists (cross-encoder
       If not, preserve original order.

    Returns: list of chunks inside the tokens budget.
    """
    if not chunks:
        return chunks

    original_chunks = list(chunks)

    # Only global rerank when there is real saliency (cross-encoder active).
    has_saliency = any(c.get("_saliency_score") is not None for c in original_chunks)
    if has_saliency:
        original_chunks.sort(
            key=lambda c: float(
                c.get("_saliency_score")
                if c.get("_saliency_score") is not None
                else c.get("score", 0.0) or 0.0
            ),
            reverse=True,
        )

    selected: list[dict] = []
    seen_keys: set[tuple] = set()
    tokens_used = 0
    budget = max_total_tokens if max_total_tokens else expansion_budget_tokens

    def _try_add(c: dict) -> bool:
        nonlocal tokens_used
        key = _chunk_dedup_key(c)
        if key in seen_keys:
            return False
        cost = _content_tokens_estimate(c.get("content", "") or "")
        if selected and (tokens_used + cost) > budget:
            return False
        selected.append(c)
        seen_keys.add(key)
        tokens_used += cost
        return True

    # – 1. Original top-final_k preserve (untouched multi-channel order) –
    for c in original_chunks:
        _try_add(c)
        if len(selected) >= final_k:
            break

    selected_original = len(selected)

    # “2. Expand siblings/parents ONLY from the original top-N anchors.”
    anchors = original_chunks[:expand_top_n]
    expanded_pool = await expand_top_chunks_with_neighbors(
        anchors,
        text_chunks_db=text_chunks_db,
        expand_top_n=expand_top_n,
        sibling_window=sibling_window,
        include_parent=include_parent,
    )

    # Filter: We just want the NEW Chunks added by the expansion.
    original_keys = {_chunk_dedup_key(c) for c in original_chunks}
    expansion_chunks = [c for c in expanded_pool if _chunk_dedup_key(c) not in original_keys]

    # “3. Add up to expansion_extra_k context chunks” –
    added_expansions = 0
    for c in expansion_chunks:
        if added_expansions >= expansion_extra_k:
            break
        if _try_add(c):
            added_expansions += 1

    selected_expansion = added_expansions
    pruned = len(original_chunks) - selected_original

    logger.info(
        f"[LateExpansion] incoming={len(original_chunks)} "
        f"expansion_pool={len(expansion_chunks)} "
        f"selected_original={selected_original} "
        f"selected_expansion={selected_expansion} "
        f"final={len(selected)} pruned_by_final_k={pruned} "
        f"rerank_mode={'saliency' if has_saliency else 'preserve_original'}"
    )

    # Cleanup: limpa scratch fields
    for c in selected:
        c.pop("__content_embedding", None)
        c.pop("_expand_rank_score", None)

    return selected


# Maintained only for backwards-compat if another module imports
async def rerank_and_truncate_after_expansion(
    chunks: list[dict],
    query: str,
    embedding_func: Any | None,
    final_k: int,
    max_token_budget: int,
) -> list[dict]:
    """DEPRECATED — use expand_and_rerank diretamente.

    Maintained for compatibility, only truncated by token and final_k,
    without reordering (preserve entry order).
    """
    if not chunks:
        return chunks
    selected: list[dict] = []
    tokens_used = 0
    for c in chunks:
        cost = _content_tokens_estimate(c.get("content", "") or "")
        if selected and (tokens_used + cost) > max_token_budget:
            continue
        selected.append(c)
        tokens_used += cost
        if len(selected) >= final_k:
            break
    return selected


__all__ = [
    "expand_and_rerank",
    "expand_top_chunks_with_neighbors",
    "rerank_and_truncate_after_expansion",
]

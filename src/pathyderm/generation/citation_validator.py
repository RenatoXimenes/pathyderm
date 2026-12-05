"""
G-Cite: Lightweight Citation Validator for PathRAG.

Replaces the previous CiteFix v3 (5-layer, 2000-line heuristic system).
With the Hybrid High-Precision architecture, the heavy lifting is done by:
1. The LLM (sees [ln:N] markers, cites [E0|ln:45] — semantic precision)
2. _resolve_evidence_ids (deterministic binding with Mathematical Clipping)

G-Cite only handles structural validation:
- ID existence check (does the cited document exist in sources?)
- Normalization (whitespace, grouped citations)
- Light enrichment (add page from source metadata if missing)
- Metrics (recall, coverage — log only, no frontend impact)
- Silent removal of invalid citations (no ⚠️ markers)
"""

import logging
import re

from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
    summarize_source_item,
)

logger = logging.getLogger("PathRAG_Agent")

# ── Regex Patterns ──────────────────────────────────────────────────────
# IDDOC_CITATION_REGEX and IDDOC_FULL_TAG_REGEX were centered in citations/matching.py
# (shared with scoring and rebind helpers). Re-export below.
from pathyderm.generation.citations.matching import (  # noqa: E402 - sectioned re-exports
    IDDOC_CITATION_REGEX,
    IDDOC_FULL_TAG_REGEX,
)

# Legacy inline formats: [1], [2], (1), Source 1, etc.
LEGACY_INLINE_REGEX = re.compile(
    r"\[\s*\d+\s*\]"
    r"|\(\s*\d+\s*\)"
    r"|(?:Source|Fonte|Ref|Doc(?:ument)?)\s*\d+",
    re.IGNORECASE,
)

# Grouped citations: [id_doc:A,B] or [id_doc:A e B]
GROUPED_CITATION_REGEX = re.compile(
    r"\[\s*id_doc:\s*[a-zA-Z0-9_-]+(?:\s*(?:,|;|/|\be\b|\band\b|\bou\b|\bor\b)\s*[a-zA-Z0-9_-]+)+\s*\]",
    re.IGNORECASE,
)

AGENT_EVIDENCE_CITATION_REGEX = re.compile(r"\[E(\d+)((?:\|[^\]]+)?)\]")


# ── Helper Functions ────────────────────────────────────────────────────
# _SEMANTIC_STOPWORDS migrated to citations/matching.py along with the scoring helpers.


# _build_valid_id_set migrated to citations/enrichment.py (canonical version).
# Re-export via aliases below — validate_and_fix_citations uses the old name.


def _split_grouped_citations(match: re.Match) -> str:
    """Split [id_doc:A,B,C] into [id_doc:A] [id_doc:B] [id_doc:C]."""
    body = re.sub(r"^\[\s*id_doc:\s*|\s*\]$", "", match.group(0), flags=re.IGNORECASE)
    parts = re.split(
        r"\s*(?:,|;|/|\be\b|\band\b|\bou\b|\bor\b)\s*",
        body,
        flags=re.IGNORECASE,
    )
    ids = [p.strip() for p in parts if re.fullmatch(r"[a-zA-Z0-9_.\-]+", p.strip())]
    if not ids:
        return match.group(0)
    return " ".join(f"[id_doc:{i}]" for i in ids)


def _resolve_agent_evidence_citations(text: str, sources: list[dict]) -> str:
    """Resolve agent-style [E0] citations using source evidence_id metadata.

    This is the deterministic fallback for answers that bypass `submit_answer`
    and reach G-Cite still using evidence IDs instead of real document IDs.
    """
    if not text or "[E" not in text or not sources:
        return text

    evidence_lookup: dict[int, dict] = {}
    for src in sources:
        try:
            evidence_id = src.get("evidence_id")
            if evidence_id is None:
                continue
            evidence_lookup[int(evidence_id)] = src
        except (TypeError, ValueError):
            continue

    def _replace(match: re.Match) -> str:
        evidence_id = int(match.group(1))
        suffix = match.group(2) or ""
        src = evidence_lookup.get(evidence_id)
        if not src:
            # Backward-compatible fallback: preserve previous behavior when we
            # only have numeric IDs and no evidence_id metadata.
            return f"[id_doc:{evidence_id}{suffix}]"

        resolved_id = (
            src.get("citation_id") or src.get("id") or src.get("document_id") or evidence_id
        )
        resolved_id_str = str(resolved_id).split("::")[0].strip()
        parts = [f"id_doc:{resolved_id_str}"]

        page = src.get("page_number") or src.get("page")
        if isinstance(page, list):
            page = page[0] if page else None
        if page is not None:
            parts.append(f"pag:{page}")

        if "|ln:" in suffix:
            parts.append(suffix.lstrip("|"))

        return "[" + "|".join(parts) + "]"

    return AGENT_EVIDENCE_CITATION_REGEX.sub(_replace, text)


def _normalize_citation_whitespace(text: str) -> str:
    """Clean up whitespace in citation tags: [id_doc: 3 ] → [id_doc:3]."""

    def _clean(m):
        inner = m.group(0)[1:-1]  # Strip [ ]
        inner = re.sub(r"\s+", "", inner)  # Remove all whitespace
        return f"[{inner}]"

    return re.sub(r"\[\s*id_doc:\s*[^\]]+\]", _clean, text, flags=re.IGNORECASE)


def _unwrap_backticked_citations(text: str) -> str:
    """Treat `[id_doc:...]` as a real citation, not inline code."""
    return re.sub(
        r"`+\s*(\[id_doc:\s*[a-zA-Z0-9_.:\-]+(?:\|[^\]]+)?\])\s*`+",
        r"\1",
        text,
        flags=re.IGNORECASE,
    )


# [Slice 28] matching/scoring Helpers extracted for citations/matching.py
from pathyderm.generation.citations.matching import (  # noqa: E402 - sectioned re-exports
    _find_best_line_span_for_claim as _find_best_line_span_for_claim_raw,
)

# [Slice 29] Source helpers extracted for citations/sources.py
from pathyderm.generation.citations.sources import (  # noqa: E402 - sectioned re-exports
    _get_source_text,
    _safe_citation_id,
)


def _find_best_line_span_for_claim(
    label: str, value: str, full_text: str, src: dict
) -> tuple[int | None, int | None, float]:
    """Wrapper that maintains the legacy subscription (src: dict) on the helper that now accepts source_text."""
    return _find_best_line_span_for_claim_raw(label, value, full_text, _get_source_text(src))


# [Slice 30] _semantic_rebind_citations extracted for citations/rebind.py
# [Slice 31] Enrichment + coverage + abstention extracted for citations/enrichment.py
from pathyderm.generation.citations.enrichment import (  # noqa: E402 - sectioned re-exports
    _build_valid_id_set,  # canonical version (substitui a local removida)
    _collapse_redundant_adjacent_citations,
    _enrich_with_page,
    _strip_orphan_citation_blocks,
    apply_abstention,
    compute_coverage_metrics,
)
from pathyderm.generation.citations.rebind import (  # noqa: E402 - sectioned re-exports
    _semantic_rebind_citations,
)

# Alias for new code
strip_invalid_citations = apply_abstention


async def validate_and_fix_citations(
    response_text: str,
    sources: list[dict],
    embedding_func=None,
    fast_llm_func=None,
    main_llm_func=None,
) -> tuple[str, list[dict], dict]:
    """G-Cite: Lightweight structural citation validation.

    Replaces the 5-layer CiteFix v3 with simple, fast checks:
    1. Split grouped citations [id_doc:A,B] → [id_doc:A] [id_doc:B]
    2. Normalize whitespace
    3. Validate ID existence (remove invalid IDs silently)
    4. Enrich with page metadata when available
    5. Compute coverage metrics (log only)

    Backward-compatible signature with CiteFix v3.
    fast_llm_func and main_llm_func are accepted but ignored (no mini-agents).
    """
    logger.info("=== [G-Cite] STARTED validation ===")
    logger.info(
        f"[G-Cite] text_len={len(response_text) if response_text else 0}, "
        f"sources={len(sources) if sources else 0}"
    )
    log_citation_event(
        "g_cite_start",
        response_len=len(response_text) if response_text else 0,
        source_count=len(sources) if sources else 0,
        response_preview=response_text,
        sources=[summarize_source_item(src) for src in (sources or [])[:25]],
    )

    if not response_text:
        metrics = compute_coverage_metrics(response_text or "")
        return response_text, [], metrics

    response_text = _unwrap_backticked_citations(response_text)
    response_text = _strip_orphan_citation_blocks(response_text)

    # --- Case: no sources → strip ALL citations ---
    if not sources:
        removed_count = 0

        def _strip_all(match):
            nonlocal removed_count
            removed_count += 1
            return ""

        stripped = IDDOC_FULL_TAG_REGEX.sub(_strip_all, response_text)
        stripped = LEGACY_INLINE_REGEX.sub(_strip_all, stripped)
        stripped = re.sub(r"\s+([,.;:!?])", r"\1", stripped)
        stripped = re.sub(r"[ \t]{2,}", " ", stripped)
        stripped = re.sub(r"\n{3,}", "\n\n", stripped).strip()

        metrics = compute_coverage_metrics(stripped)

        if removed_count > 0:
            logger.warning(f"[G-Cite] Removed {removed_count} citation(s) — no sources provided")
            return (
                stripped,
                [{"status": "removed_no_sources", "removed_count": removed_count}],
                metrics,
            )

        return stripped, [], metrics

    # --- Normal flow: validate and fix ---
    corrections = []
    valid_ids = _build_valid_id_set(sources)

    # Step 0: Resolve agent-style evidence references [E0] using source.evidence_id.
    response_text = _resolve_agent_evidence_citations(response_text, sources)

    # Step 1: Split grouped citations
    response_text = GROUPED_CITATION_REGEX.sub(_split_grouped_citations, response_text)
    # Also handle alternative grouping patterns
    response_text = re.sub(
        r"\[\s*(?:\s*(?:id_doc:\s*)?[a-zA-Z0-9_.\-]+\s*[,;]+\s*)+\s*(?:id_doc:\s*)?[a-zA-Z0-9_.\-]+\s*\]",
        _split_grouped_citations,
        response_text,
    )

    # Merge less specific adjacent citations (e.g. [id_doc:4|pag:5] next to [id_doc:4|ln:142])
    # Keep running to handle multiple adjacent duplicates
    prev = None
    while prev != response_text:
        prev = response_text
        # Remove suffix-less or pag-only before specific
        response_text = re.sub(
            r"\[id_doc:([a-zA-Z0-9_.\-]+)(?:\|pag:\d+)?\]\s*[,;]*\s*\[id_doc:\1((?:\|pag:\d+)?\|ln:[^\]]+)\]",
            r"[id_doc:\1\2]",
            response_text,
        )
        # Remove suffix-less or pag-only after specific
        response_text = re.sub(
            r"\[id_doc:([a-zA-Z0-9_.\-]+)((?:\|pag:\d+)?\|ln:[^\]]+)\]\s*[,;]*\s*\[id_doc:\1(?:\|pag:\d+)?\]",
            r"[id_doc:\1\2]",
            response_text,
        )
        # Remove exact identical consecutive
        response_text = re.sub(r"(\[id_doc:[^\]]+\])(?:\s*[,;]*\s*\1)+", r"\1", response_text)
        response_text = _collapse_redundant_adjacent_citations(response_text)

    # Step 2: Normalize whitespace in tags
    response_text = _normalize_citation_whitespace(response_text)

    # Step 3: Validate ID existence → remove invalid
    invalid_count = 0

    def _validate_id(m):
        nonlocal invalid_count
        id_match = re.search(r"id_doc:\s*([a-zA-Z0-9_.:\-]+)", m.group(0), re.IGNORECASE)
        if not id_match:
            invalid_count += 1
            return ""
        doc_id = id_match.group(1).strip()
        safe_doc_id = _safe_citation_id(doc_id)
        if doc_id in valid_ids or safe_doc_id in valid_ids:
            if safe_doc_id != doc_id:
                return re.sub(
                    r"(id_doc:\s*)" + re.escape(doc_id),
                    lambda sub_match: sub_match.group(1) + safe_doc_id,
                    m.group(0),
                    count=1,
                    flags=re.IGNORECASE,
                )
            return m.group(0)
        # Try numeric form
        numeric = re.sub(r"^(?:doc|chunk)-", "", doc_id)
        if numeric in valid_ids:
            return m.group(0)
        # Invalid → remove silently
        invalid_count += 1
        logger.warning(f"[G-Cite] Removed hallucinated citation: {m.group(0)}")
        return ""

    response_text = IDDOC_FULL_TAG_REGEX.sub(_validate_id, response_text)

    if invalid_count > 0:
        corrections.append(
            {
                "status": "removed_invalid",
                "count": invalid_count,
                "reason": "Citation IDs not found in retrieved sources",
            }
        )

    # Step 4: Enrich with page metadata
    response_text = _enrich_with_page(response_text, sources)

    # Step 4.5: Conservative semantic rebind for obviously wrong citations.
    # This catches cases where the cited ID exists structurally, but points to a
    # clearly unrelated chunk (e.g. "Hospital" cited to a line about "Assessor").
    response_text, semantic_corrections = _semantic_rebind_citations(response_text, sources)
    if semantic_corrections:
        corrections.extend(semantic_corrections)

    # Step 4.6: Remove broad duplicate citations that survived rebind/reanchor.
    response_text = _collapse_redundant_adjacent_citations(response_text)

    inline_ids = IDDOC_CITATION_REGEX.findall(response_text)
    monotonic_id = None
    if inline_ids:
        unique_ids = sorted(set(inline_ids))
        if len(inline_ids) >= 3 and len(unique_ids) == 1:
            monotonic_id = unique_ids[0]
            log_citation_event(
                "g_cite_monotonic_citation_detected",
                level="warning",
                citation_id=monotonic_id,
                total_citations=len(inline_ids),
                response_preview=response_text,
            )

    # Step 5: Clean up any leaked [ln:N] markers (copied from context by LLM)
    # These are bare line markers NOT inside a citation tag — just noise
    response_text = re.sub(r"\[ln:\d+(?:-\d+)?\]\s*", "", response_text)

    # Step 6: Final cleanup
    response_text = re.sub(r"\s+([,.;:!?])", r"\1", response_text)
    response_text = re.sub(r"[ \t]{2,}", " ", response_text)
    response_text = re.sub(r"\n{3,}", "\n\n", response_text)
    response_text = response_text.strip()

    # Step 7: Compute metrics
    metrics = compute_coverage_metrics(response_text)
    metrics["removed_citations"] = invalid_count

    logger.info(
        f"[G-Cite] DONE: {invalid_count} removed, "
        f"recall={metrics.get('recall', 'N/A')}, "
        f"total_citations={metrics.get('total_citations', 0)}"
    )
    log_citation_event(
        "g_cite_complete",
        removed_invalid=invalid_count,
        corrections=corrections,
        metrics=metrics,
        monotonic_citation_id=monotonic_id,
        response_preview=response_text,
    )

    return response_text, corrections, metrics

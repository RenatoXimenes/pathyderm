"""
[Slice 31] Citation Enrichment / Coverage / Abstention — Extracted from citation_validator.py.

Post-processing operations applied to the final response before delivery
to user:

    _collapse_redundant_adjacent_citations — collapses adjacent tags of it
        source, preferring the more specific (with ln:N instead of only pag:N).
    _enrich_with_page — inject ?pag:N into pageless tags
        using page_map of source_registry.
    compute_coverage_metrics — paragraph-level cover metrics
        (used in telemetry; no impact on the frontend).
    apply_abstention — silent strip of quotes with
        Invalid IDs (without warning in text).

Dependencies:
    - citations/matching.py → regexes + line range helpers
    - citations/sources.py   → _extract_doc_id_from_tag, _build_valid_id_set-like
"""

import logging
import re

from .matching import (
    IDDOC_CITATION_REGEX,
    IDDOC_FULL_TAG_REGEX,
    _extract_line_range_from_tag,
    _extract_page_from_tag,
    _ranges_overlap,
)
from .sources import _extract_doc_id_from_tag, _safe_citation_id

logger = logging.getLogger("PathRAG_Agent")


def _normalize_doc_id(raw: str | None) -> str:
    """Normalize doc-id for equality comparison: strip `doc-`/`chunk-` prefix.

    `_chunk_id_doc` (focused_qa_engine) prepends `doc-` to numeric IDs while
    `_build_citation_tag_from_source_with_lines` (citations/sources) does not.
    Normalizing here makes `197` and `doc-197` compare equal.
    """
    if not raw:
        return ""
    return re.sub(r"^(?:doc|chunk)-", "", raw.strip()).lower()


def _collapse_redundant_adjacent_citations(text: str) -> str:
    """Collapse adjacent citations of the same source, keeping the most specific.

    Examples:
        [id_doc:2480|pag:1|ln:2-28] [id_doc:2480|pag:1|ln:13] -> keep ln:13
        [id_doc:2480|pag:1] [id_doc:2480|pag:1|ln:13]         -> keep ln:13
        [id_doc:197|pag:5] [id_doc:doc-197|pag:5|ln:118-145]  -> keep doc-form
    """

    def _choose(left: str, right: str) -> str | None:
        left_id = _normalize_doc_id(_extract_doc_id_from_tag(left))
        right_id = _normalize_doc_id(_extract_doc_id_from_tag(right))
        if not left_id or left_id != right_id:
            return None

        left_page = _extract_page_from_tag(left)
        right_page = _extract_page_from_tag(right)
        if left_page is not None and right_page is not None and left_page != right_page:
            return None

        left_range = _extract_line_range_from_tag(left)
        right_range = _extract_line_range_from_tag(right)
        left_has_lines = left_range[0] is not None
        right_has_lines = right_range[0] is not None

        if left == right:
            return left
        if left_has_lines and not right_has_lines:
            return left
        if right_has_lines and not left_has_lines:
            return right
        if left_has_lines and right_has_lines:
            l_start, l_end = left_range
            r_start, r_end = right_range
            if _ranges_overlap(l_start, l_end, r_start, r_end):
                left_span = (l_end or l_start) - l_start
                right_span = (r_end or r_start) - r_start
                return left if left_span <= right_span else right
        return None

    pair_re = re.compile(r"(\[id_doc:[^\]]+\])\s*[,;]*\s*(\[id_doc:[^\]]+\])")
    prev = None
    while prev != text:
        prev = text

        def _merge(match: re.Match) -> str:
            left = match.group(1)
            right = match.group(2)
            chosen = _choose(left, right)
            return chosen if chosen else match.group(0)

        text = pair_re.sub(_merge, text)

    text = _dedupe_same_line_citations(text)
    return text


def _dedupe_same_line_citations(text: str) -> str:
    """Remove duplicate citations on the same sentence/line.

    Catches non-adjacent dupes like `[A][B][A]` → `[A][B]` that survive the
    adjacent-pair collapse. Comparison uses normalized doc-id + page + ln span,
    so `[id_doc:197|pag:5|ln:133-139]` and `[id_doc:doc-197|pag:5|ln:133-139]`
    count as the same citation and the second occurrence is dropped.
    """
    lines: list[str] = []
    for line in text.split("\n"):
        seen: set[tuple[str, int | None, int | None, int | None]] = set()

        def _dedupe(m: re.Match) -> str:
            tag = m.group(0)
            key = (
                _normalize_doc_id(_extract_doc_id_from_tag(tag)),
                _extract_page_from_tag(tag),
                *_extract_line_range_from_tag(tag),
            )
            if not key[0]:
                return tag
            if key in seen:  # noqa: B023 - closure is consumed within this iteration
                return ""
            seen.add(key)  # noqa: B023 - closure is consumed within this iteration
            return tag

        new_line = IDDOC_FULL_TAG_REGEX.sub(_dedupe, line)
        new_line = re.sub(r"[ \t]{2,}", " ", new_line)
        new_line = re.sub(r"\s+([,.;:!?])", r"\1", new_line)
        lines.append(new_line)
    return "\n".join(lines)


_ORPHAN_QUOTED_CITATION_RE = re.compile(r"^\s*[\"“”`>\s]*\[id_doc:[^\]]+\][\"“”`\s]*$")


def _strip_orphan_citation_blocks(text: str) -> str:
    """Drop standalone citation-only lines/paragraphs.

    Targets the bug where LLM emits a final block like:
        `\\n\\n"[id_doc:doc-197|pag:5|ln:118-145]"`
    — quotes/backticks/blockquote markers wrapping nothing but a tag.

    Markdown blockquotes with literal text (e.g. `> "real excerpt" [id_doc:X]`)
    are preserved; only blocks where the citation is the *entire* substantive
    content of the paragraph are removed.
    """
    if not text or "[id_doc:" not in text:
        return text

    paragraphs = text.split("\n\n")
    cleaned: list[str] = []
    for para in paragraphs:
        stripped = para.strip()
        if not stripped:
            cleaned.append(para)
            continue

        non_citation = IDDOC_FULL_TAG_REGEX.sub("", stripped)
        non_citation = re.sub(r"[\"“”`>\s]+", "", non_citation)
        if non_citation:
            cleaned.append(para)
            continue

        # Paragraph has only citation tags + decorative wrappers (quotes, `>`).
        if "[id_doc:" in stripped:
            continue
        cleaned.append(para)

    result = "\n\n".join(cleaned)

    # Also strip quote-only wrappers around a bare citation that survived inline.
    result = re.sub(
        r"[\"“”]\s*(\[id_doc:[^\]]+\])\s*[\"“”]",
        r"\1",
        result,
    )
    return result


def _enrich_with_page(text: str, sources: list[dict]) -> str:
    """Add |pag:Y to citations that have [id_doc:X] without page info."""
    if not sources:
        return text

    page_map: dict[str, int] = {}
    for src in sources:
        page = src.get("page_number") or src.get("page")
        if page is not None:
            if isinstance(page, list):
                page = page[0] if page else None
            if page is not None:
                for key in ("id", "citation_id", "document_id"):
                    val = src.get(key)
                    if val:
                        val_str = str(val).strip()
                        page_map[val_str] = int(page)
                        page_map[_safe_citation_id(val_str)] = int(page)

    if not page_map:
        return text

    def _add_page(m):
        full_tag = m.group(0)
        if "|pag:" in full_tag.lower():
            return full_tag
        id_match = re.search(r"id_doc:\s*([a-zA-Z0-9_.:\-]+)", full_tag, re.IGNORECASE)
        if not id_match:
            return full_tag
        doc_id = id_match.group(1).strip()
        page = page_map.get(doc_id)
        if page is None:
            return full_tag
        if "|ln:" in full_tag:
            return full_tag.replace("|ln:", f"|pag:{page}|ln:")
        return full_tag[:-1] + f"|pag:{page}]"

    return IDDOC_FULL_TAG_REGEX.sub(_add_page, text)


def compute_coverage_metrics(text: str) -> dict:
    """Paragraph-level quote coverage metrics (telemetry, no effect on IU)."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip() and len(p.strip()) > 30]
    total = len(paragraphs)
    cited = sum(1 for p in paragraphs if IDDOC_CITATION_REGEX.search(p))
    uncited = total - cited
    recall = cited / max(total, 1)
    return {
        "total_paragraphs": total,
        "cited_paragraphs": cited,
        "uncited_paragraphs": uncited,
        "recall": round(recall, 3),
        "total_citations": len(IDDOC_CITATION_REGEX.findall(text)),
    }


def _build_valid_id_set(sources: list[dict]) -> set:
    """Build a set of all valid citation IDs from sources (also numeric-only form)."""
    valid_ids: set[str] = set()
    if not sources:
        return valid_ids

    for src in sources:
        for key in (
            "id",
            "citation_id",
            "document_id",
            "doc_id",
            "full_doc_id",
            "chunk_id",
        ):
            val = src.get(key)
            if val:
                val_str = str(val).strip()
                if val_str:
                    valid_ids.add(val_str)
                    safe_val = _safe_citation_id(val_str)
                    if safe_val and safe_val != val_str:
                        valid_ids.add(safe_val)
                    numeric = re.sub(r"^(?:doc|chunk)-", "", val_str)
                    if numeric != val_str:
                        valid_ids.add(numeric)
    return valid_ids


def apply_abstention(response_text: str, sources: list[dict] | None = None) -> tuple[str, int, int]:
    """Strip invalid citation tags silently. No ⚠️ markers injected.

    Backward-compatible signature: (text, sources) -> (text, removed_count, rescued_count)
    Renamed conceptually to 'strip_invalid_citations' but keeping name for compatibility.
    """
    if not response_text:
        return response_text, 0, 0

    valid_ids = _build_valid_id_set(sources or [])
    removed_count = 0

    def _check_citation(m):
        nonlocal removed_count
        id_match = re.search(r"id_doc:\s*([a-zA-Z0-9_.:\-]+)", m.group(0), re.IGNORECASE)
        if not id_match:
            removed_count += 1
            return ""
        doc_id = id_match.group(1).strip()
        safe_doc_id = _safe_citation_id(doc_id)
        if valid_ids and doc_id not in valid_ids and safe_doc_id not in valid_ids:
            numeric = re.sub(r"^(?:doc|chunk)-", "", doc_id)
            if numeric not in valid_ids:
                removed_count += 1
                return ""
        if safe_doc_id != doc_id:
            return re.sub(
                r"(id_doc:\s*)" + re.escape(doc_id),
                lambda sub_match: sub_match.group(1) + safe_doc_id,
                m.group(0),
                count=1,
                flags=re.IGNORECASE,
            )
        return m.group(0)

    result = IDDOC_FULL_TAG_REGEX.sub(_check_citation, response_text)

    # Clean up orphaned whitespace
    result = re.sub(r"\s+([,.;:!?])", r"\1", result)
    result = re.sub(r"[ \t]{2,}", " ", result)
    result = re.sub(r"\n{3,}", "\n\n", result)

    if removed_count > 0:
        logger.warning(
            f"[G-Cite] Removed {removed_count} invalid citation(s) "
            f"(IDs not found in {len(valid_ids)} valid sources)"
        )

    return result.strip(), removed_count, 0

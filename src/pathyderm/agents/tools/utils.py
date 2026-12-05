from typing import Any


# -----------------------------------------------------------------------------
# Regex Normalization Helpers
# -----------------------------------------------------------------------------
def _normalize_regex_for_postgres(pattern: str) -> str:
    """Standardizes Regex syntax patterns Python/PCRE for PostgreSQL POSIX.

    PostgreSQL uses native POSIX regex where several common shortcuts (such as ``\b``)
    do not exist. This function converts transparently so that LLM does not
    need to know the differences — inspired by Claude Code pattern of
    "input normalization at the boundary".
    """
    import re as _re

    # \b (word boundary) → \y (PostgreSQL POSIX equivalent)
    normalized = _re.sub(r"(?<!\\)\\b", r"\\y", pattern)
    # \d → [0-9], \w → [a-zA-Z0-9_] (POSIX doesn't support shorthand classes)
    normalized = _re.sub(r"(?<!\\)\\d", "[0-9]", normalized)
    normalized = _re.sub(r"(?<!\\)\\w", "[a-zA-Z0-9_]", normalized)
    return normalized


# -----------------------------------------------------------------------------
# ID Normalization Helpers
# -----------------------------------------------------------------------------
def _normalize_doc_id(raw_id: str) -> str:
    """Normalize document ID at tool boundary.

    LLMs frequently pass bare numeric IDs ('2436') but the DB stores 'doc-2436'.
    This auto-prefixes when needed, eliminating wasted iterations from format discovery.
    Passes through IDs that already have a prefix or contain chunk separators (::).
    """
    raw_id = str(raw_id).strip()
    # Already prefixed or contains chunk path — pass through
    if raw_id.startswith("doc-") or raw_id.startswith("chunk-") or "::" in raw_id:
        return raw_id
    # Bare numeric ID → add doc- prefix
    if raw_id.isdigit():
        return f"doc-{raw_id}"
    return raw_id


def resolve_canonical_doc_id(raw_doc_id: Any, memory) -> tuple[str, str | None]:
    """Resolves the canonical document ID using SourceRegistry or Legacy scratchpad."""
    doc_id_str = _normalize_doc_id(str(raw_doc_id))
    actual_doc_id = doc_id_str
    fallback_uuid = None

    # 1. Primary resolution: SourceRegistry (SOTA Citation pattern)
    if memory and hasattr(memory, "source_registry"):
        # Try as evidence_id first
        raw_val = str(raw_doc_id).strip()
        record = None
        if raw_val.isdigit():
            record = memory.source_registry.get(int(raw_val))
        if not record:
            record = memory.source_registry.get_by_doc_id(raw_val)
        if not record and raw_val.startswith("doc-") and raw_val[4:].isdigit():
            record = memory.source_registry.get(int(raw_val[4:]))

        if record:
            actual_doc_id = record.document_id
            fallback_uuid = record.full_doc_id

    # 2. Legacy fallback
    if (actual_doc_id == doc_id_str) and memory and "retrieved_context_data" in memory.scratchpad:
        mapped_item = memory.scratchpad["retrieved_context_data"].get(doc_id_str)
        if (
            not mapped_item
            and str(raw_doc_id).strip() in memory.scratchpad["retrieved_context_data"]
        ):
            mapped_item = memory.scratchpad["retrieved_context_data"].get(str(raw_doc_id).strip())
        if not mapped_item and str(raw_doc_id).strip().startswith("doc-"):
            bare_id = str(raw_doc_id).strip()[4:]
            if bare_id in memory.scratchpad["retrieved_context_data"]:
                mapped_item = memory.scratchpad["retrieved_context_data"].get(bare_id)

        if mapped_item:
            # We want the FULL document to read. A chunk's original_uuid won't help us fetch the full text in full_docs!
            extracted_id = (
                mapped_item.get("full_doc_id")
                or mapped_item.get("document_id")
                or mapped_item.get("original_uuid")
                or doc_id_str
            )
            actual_doc_id = str(extracted_id)
            fallback_val = mapped_item.get("original_uuid")
            fallback_uuid = str(fallback_val) if fallback_val else None

    return actual_doc_id, fallback_uuid


# -----------------------------------------------------------------------------
# INTELLIGENT TRUNCEMENT OF OUTPUT (Inspired by Claude Code maxResultSizeChars)
# -----------------------------------------------------------------------------

# Tools that return raw content are truncated with pagination hint.
# This teaches the model to use offset/limit instead of receiving cut blocks without context.
_TRUNCATABLE_TOOLS = frozenset(
    {
        "read_chunk_detail",
        "read_document",
        "keyword_search",
        "exact_search",
        "grep_search_db",
        "web_fetch",
    }
)
_MAX_TOOL_OUTPUT_CHARS = 12000


def _truncate_tool_output(
    output: str, tool_name: str, max_chars: int = _MAX_TOOL_OUTPUT_CHARS
) -> str:
    """Trunca tool output with pagination hint if exceeding max_chars.

    Inspired by Claude Code (truncation.ts): when output exceeds the limit,
    returns the first N chars + clear instruction on how to recover the rest.
    """
    if tool_name not in _TRUNCATABLE_TOOLS:
        return output
    if len(output) <= max_chars:
        return output

    truncated = output[:max_chars]
    remaining = len(output) - max_chars

    # Try cutting a line break so you don't break a word
    last_newline = truncated.rfind("\n", max_chars - 500)
    if last_newline > max_chars // 2:
        truncated = truncated[:last_newline]
        remaining = len(output) - last_newline

    hint = (
        f"\n\n[⚠️ OUTPUT TRUNCADO: {remaining:,} caracteres restantes não exibidos. "
        f"Use offset_chars={len(truncated)} na próxima chamada para continuar a leitura.]"
    )
    return truncated + hint

import re
from typing import Any

_DOC_ID_RE = re.compile(r"^doc-(\d+)$")
_LINE_RE = re.compile(r"^\[(?:L|ln):(\d+)\]", re.IGNORECASE)


async def normalize_chunk_for_xml(
    t: dict[str, Any], fallback_index: int, full_docs_db: Any = None
) -> tuple[dict[str, Any], Any, str, str, str, str]:
    """
    Normalizes a chunk's metadata (IDs, filenames, lines) for XML injection.
    Returns: (mutated_chunk, final_id, filename, page_str, lines_str, content)
    """
    if "id" in t:
        t["original_uuid"] = t["id"]

    content = t.get("content", "")
    filename = t.get("filename") or t.get("meta", {}).get("filename")

    full_doc_id = (
        t.get("full_doc_id")
        or t.get("meta", {}).get("full_doc_id")
        or t.get("doc_id")
        or t.get("meta", {}).get("doc_id")
    )
    if full_doc_id:
        t["full_doc_id"] = full_doc_id

    document_id = (
        t.get("document_id")
        or t.get("meta", {}).get("document_id")
        or t.get("parent_doc_id")
        or t.get("meta", {}).get("parent_doc_id")
    )

    if not filename and full_docs_db and "full_doc_id" in t:
        doc_data = await full_docs_db.get_by_id(t["full_doc_id"])
        if doc_data:
            filename = doc_data.get("filename")
            if not document_id:
                document_id = doc_data.get("document_id") or doc_data.get("parent_doc_id")

    if document_id:
        t["document_id"] = document_id

    # Use deterministic document_id for citation mapping to prevent index hallucination
    final_id = document_id or t.get("original_uuid") or fallback_index

    # Normalize: strip "doc-" prefix to avoid LLM seeing both "207" and "doc-207"
    final_id_str = str(final_id)
    numeric_match = _DOC_ID_RE.match(final_id_str)
    if numeric_match:
        final_id = int(numeric_match.group(1))

    t["citation_id"] = str(final_id)
    t["id"] = final_id

    if filename:
        t["filename"] = filename
        t["source_filename"] = filename

    page_numbers = t.get("page_number") or [1]
    if isinstance(page_numbers, list):
        page_str = str(page_numbers[0]) if page_numbers else "1"
    else:
        page_str = str(page_numbers)

    start_line = t.get("start_line")
    if start_line is None:
        start_line = t.get("meta", {}).get("start_line")
    end_line = t.get("end_line") or t.get("meta", {}).get("end_line")

    if start_line is not None:
        from pathyderm.lib.utils import inject_line_numbers

        content = inject_line_numbers(content, start_line, filename)
        t["content"] = content

        lines = content.strip().split("\n")
        real_start, real_end = None, None

        for row in lines:
            m = _LINE_RE.match(row.strip())
            if m:
                real_start = int(m.group(1))
                break
        for row in reversed(lines):
            m = _LINE_RE.match(row.strip())
            if m:
                real_end = int(m.group(1))
                break

        if real_start is not None:
            start_line = t["start_line"] = real_start
        if real_end is not None:
            end_line = t["end_line"] = real_end

    lines_str = f"{start_line}-{end_line}" if start_line is not None and end_line else ""

    return t, final_id, filename, page_str, lines_str, content

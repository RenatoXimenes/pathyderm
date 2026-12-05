"""
[Slice 29] Source Helpers — Extracted from citation_validator.py (Strangler Fig)

Manipulates the representation of `source dicts` (retrieval results) and
converts between `[id_doc:...]` tags and the underlying dict.

Exports:
    _build_source_lookup — Index by citation_id/id/doc_id/chunk_id
    _get_source_text                — validation_content | content | content_preview | meta.{description,content}
    _extract_doc_id_from_tag        — "[id_doc:abc|pag:3]" → "abc"
    _build_citation_tag_from_source — call the line-aware helper with defaults
    _build_citation_tag_from_source_with_lines — optional pag/ln canonical tag
"""

import re


def _safe_citation_id(value: object) -> str:
    """Return an ID safe for `[id_doc:...]` tags and frontend lookup links."""
    text = str(value or "").strip()
    if not text:
        return ""
    return text.replace("::", "_")


def _build_source_lookup(sources: list[dict]) -> dict[str, list[dict]]:
    lookup: dict[str, list[dict]] = {}
    for src in sources:
        for key in (
            "citation_id",
            "id",
            "document_id",
            "doc_id",
            "full_doc_id",
            "chunk_id",
        ):
            val = src.get(key)
            if val is not None:
                val_str = str(val).strip()
                for alias in {val_str, _safe_citation_id(val_str)}:
                    if alias and alias not in lookup:
                        lookup[alias] = []
                    if alias:
                        lookup[alias].append(src)
    return lookup


def _get_source_text(src: dict) -> str:
    text = src.get("validation_content") or src.get("content") or src.get("content_preview")
    if text:
        return str(text)
    meta = src.get("meta") if isinstance(src.get("meta"), dict) else {}
    return str(meta.get("description") or meta.get("content") or "")


def _infer_page_for_line(src: dict, line_number: int | None) -> int | None:
    if line_number is None:
        return None

    current_page = None
    best_page = None
    for raw_line in _get_source_text(src).splitlines():
        line_match = re.match(r"\[ln:(\d+)\]", raw_line.strip())
        marker_match = re.search(r"<!--\s*Page\s+(\d+)\s*-->", raw_line, re.IGNORECASE)
        source_line = int(line_match.group(1)) if line_match else None

        if marker_match and (source_line is None or source_line <= line_number):
            current_page = int(marker_match.group(1))
        if source_line is not None:
            if source_line > line_number:
                break
            if current_page is not None:
                best_page = current_page

    return best_page


def _extract_doc_id_from_tag(tag: str) -> str | None:
    m = re.search(r"id_doc:\s*([a-zA-Z0-9_.:\-]+)", tag, re.IGNORECASE)
    return m.group(1).strip() if m else None


def _build_citation_tag_from_source_with_lines(
    src: dict,
    start_line_override: int | None = None,
    end_line_override: int | None = None,
) -> str | None:
    primary_id = src.get("citation_id") or src.get("id") or src.get("document_id")
    if primary_id is None:
        return None

    primary_id_str = _safe_citation_id(primary_id)
    parts = [f"id_doc:{primary_id_str}"]

    meta = src.get("meta") if isinstance(src.get("meta"), dict) else {}
    start_line = start_line_override if start_line_override is not None else src.get("start_line")
    if start_line is None:
        start_line = meta.get("start_line")
    end_line = end_line_override if end_line_override is not None else src.get("end_line")
    if end_line is None:
        end_line = meta.get("end_line")

    page = _infer_page_for_line(src, start_line)
    if page is None:
        page = src.get("page_number") or src.get("page")
    if isinstance(page, list):
        page = page[0] if page else None
    if page is not None:
        parts.append(f"pag:{page}")

    if start_line is not None:
        if end_line is not None and end_line != start_line:
            parts.append(f"ln:{start_line}-{end_line}")
        else:
            parts.append(f"ln:{start_line}")

    return "[" + "|".join(parts) + "]"


def _build_citation_tag_from_source(src: dict) -> str | None:
    return _build_citation_tag_from_source_with_lines(src)

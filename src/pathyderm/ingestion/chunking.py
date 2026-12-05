import bisect
import re

from pathyderm.lib.utils import (
    decode_tokens_by_tiktoken,
    encode_string_by_tiktoken,
    logger,
)


def heal_page_splits(content: str) -> str:
    r"""
    Heuristic to heal words split across pages by moving the page marker.
    Example: "BR <!-- Page 2 --> ENDA" -> "<!-- Page 2 --> BR ENDA"
    """
    pattern = r"(\b\w+)(\s*(?:\[(?:L|ln:)\d+\]\s*)*)(<!-- Page \d+ -->)"

    def repl(match):
        word = match.group(1)
        middle = match.group(2)
        marker = match.group(3)
        return f"{marker}{middle}{word}"

    return re.sub(pattern, repl, content)


# ═══════════════════════════════════════════════════════
# Markdown Header Splitter (Phase 1)
# ═══════════════════════════════════════════════════════

_MD_HEADER_PATTERN = re.compile(r"^(#{1,6})\s+(.+)$", re.MULTILINE)


def _split_by_markdown_headers(content: str) -> list[dict]:
    """
    Split content by Markdown headers (# through ######).
    Returns list of sections with metadata about the header hierarchy.

    Each section dict:
      - "content": section text (including nested sub-headers)
      - "header": the header text (e.g. "Introduction")
      - "level": header depth (1 for #, 2 for ##, etc.)
      - "char_start": global character start index in content
      - "char_end": global character end index in content
    """
    headers = list(_MD_HEADER_PATTERN.finditer(content))

    if not headers:
        return [
            {
                "content": content,
                "header": "",
                "level": 0,
                "char_start": 0,
                "char_end": len(content),
            }
        ]

    sections = []

    # Text before the first header (preamble)
    if headers[0].start() > 0:
        preamble = content[: headers[0].start()]
        if preamble.strip():
            sections.append(
                {
                    "content": preamble,
                    "header": "",
                    "level": 0,
                    "char_start": 0,
                    "char_end": headers[0].start(),
                }
            )

    for i, header_match in enumerate(headers):
        level = len(header_match.group(1))
        header_text = header_match.group(2).strip()
        section_start = header_match.start()

        if i < len(headers) - 1:
            section_end = headers[i + 1].start()
        else:
            section_end = len(content)

        section_content = content[section_start:section_end]
        if section_content.strip():
            sections.append(
                {
                    "content": section_content,
                    "header": header_text,
                    "level": level,
                    "char_start": section_start,
                    "char_end": section_end,
                }
            )

    return sections


# ═══════════════════════════════════════════════════════
# Recursive Character Splitter (Phase 2)
# ═══════════════════════════════════════════════════════

_SEPARATORS = ["\n\n", "\n", ". ", " "]


def _recursive_split(
    text: str,
    max_token_size: int,
    overlap_token_size: int,
    tiktoken_model: str,
    separators: list[str] = None,
) -> list[str]:
    """
    Recursively split text by hierarchical separators until each piece
    fits within max_token_size. Inspired by Dify/LangChain's
    RecursiveCharacterTextSplitter.

    Order: paragraph breaks → line breaks → sentence ends → words
    """
    if separators is None:
        separators = _SEPARATORS

    tokens = encode_string_by_tiktoken(text, model_name=tiktoken_model)
    if len(tokens) <= max_token_size:
        return [text]

    # Try each separator level
    for sep in separators:
        if sep in text:
            parts = text.split(sep)
            chunks = []
            current_chunk = ""

            for part in parts:
                candidate = f"{current_chunk}{sep}{part}" if current_chunk else part
                candidate_tokens = encode_string_by_tiktoken(candidate, model_name=tiktoken_model)

                if len(candidate_tokens) <= max_token_size:
                    current_chunk = candidate
                else:
                    if current_chunk:
                        chunks.append(current_chunk)
                    # If a single part is still too big, recurse deeper
                    part_tokens = encode_string_by_tiktoken(part, model_name=tiktoken_model)
                    if len(part_tokens) > max_token_size:
                        remaining_seps = separators[separators.index(sep) + 1 :]
                        if remaining_seps:
                            sub_chunks = _recursive_split(
                                part,
                                max_token_size,
                                overlap_token_size,
                                tiktoken_model,
                                remaining_seps,
                            )
                            chunks.extend(sub_chunks)
                        else:
                            # Last resort: hard token window slice
                            chunks.extend(
                                _hard_token_split(
                                    part,
                                    max_token_size,
                                    overlap_token_size,
                                    tiktoken_model,
                                )
                            )
                        current_chunk = ""
                    else:
                        current_chunk = part

            if current_chunk:
                chunks.append(current_chunk)

            if chunks:
                return _apply_overlap(chunks, overlap_token_size, tiktoken_model)

    # No separator worked — hard token split
    return _hard_token_split(text, max_token_size, overlap_token_size, tiktoken_model)


def _hard_token_split(
    text: str,
    max_token_size: int,
    overlap_token_size: int,
    tiktoken_model: str,
) -> list[str]:
    """
    Last resort: split by raw token window (same as PathRAG Original).
    """
    tokens = encode_string_by_tiktoken(text, model_name=tiktoken_model)
    step = max(1, max_token_size - overlap_token_size)
    chunks = []
    for start in range(0, len(tokens), step):
        chunk_tokens = tokens[start : start + max_token_size]
        chunk_text = decode_tokens_by_tiktoken(chunk_tokens, model_name=tiktoken_model)
        chunks.append(chunk_text.strip())
    return chunks


def _apply_overlap(
    chunks: list[str],
    overlap_token_size: int,
    tiktoken_model: str,
) -> list[str]:
    """
    Apply token-based overlap between adjacent chunks for context continuity.
    """
    if overlap_token_size <= 0 or len(chunks) <= 1:
        return chunks

    result = [chunks[0]]

    for i in range(1, len(chunks)):
        prev_tokens = encode_string_by_tiktoken(chunks[i - 1], model_name=tiktoken_model)
        overlap_text = ""
        if len(prev_tokens) > overlap_token_size:
            overlap_tokens = prev_tokens[-overlap_token_size:]
            overlap_text = decode_tokens_by_tiktoken(overlap_tokens, model_name=tiktoken_model)

        if overlap_text:
            result.append(f"{overlap_text.strip()} {chunks[i]}")
        else:
            result.append(chunks[i])

    return result


# ═══════════════════════════════════════════════════════
# Phase 3: Reverse Page Mapping
# ═══════════════════════════════════════════════════════


def _resolve_page_numbers(
    chunk_text: str,
    chunk_global_start: int,
    chunk_global_end: int,
    page_map: list[tuple[int, int, int]],
) -> list[int]:
    """
    Determine which page(s) a chunk belongs to via geometric mapping.
    Uses the global character index of the chunk within the full document.

    Returns a list of page numbers, with the primary page first.
    """
    if not page_map:
        return [1]

    pages = []
    for p_start, p_end, p_num in page_map:
        # Check if chunk overlaps with this page range
        if chunk_global_start < p_end and chunk_global_end > p_start:
            pages.append(p_num)

    return pages if pages else [1]


def _find_chunk_in_content(chunk_text: str, content: str, search_start: int = 0) -> int:
    """Find the exact position of a chunk in the full content."""
    # Try exact substring match first
    pos = content.find(chunk_text, search_start)
    if pos != -1:
        return pos

    # Try with stripped whitespace
    stripped = chunk_text.strip()
    if stripped:
        pos = content.find(stripped, search_start)
        if pos != -1:
            return pos

    # Try first 80 chars as anchor
    anchor = stripped[:80] if len(stripped) >= 80 else stripped
    if anchor:
        pos = content.find(anchor, search_start)
        if pos != -1:
            return pos

    return -1


# ═══════════════════════════════════════════════════════
# Main Entry Point (preserved contract)
# ═══════════════════════════════════════════════════════


def chunking_by_token_size(
    content: str,
    overlap_token_size=128,
    max_token_size=1024,
    min_token_size=100,
    tiktoken_model="gpt-4o",
    page_map: list[tuple[int, int, int]] = None,
):
    """
    Hybrid Markdown + Recursive Character chunking.

    Phase 0: Clean content (heal page splits), build page_map
    Phase 1: Split by Markdown headers (semantic sections)
    Phase 2: For oversized sections, apply Recursive Character Splitter
    Phase 3: Reverse-map each chunk to its page(s) via char_index

    Returns the same contract as before:
    [
        {
            "tokens": int,
            "content": str,
            "chunk_order_index": int,
            "page_number": [int],
            "char_index": int,
            "start_line": int,
            "end_line": int,
        }
    ]
    """
    logger.info(
        f"chunking_by_token_size called with max_token_size={max_token_size}, "
        f"content_len={len(content)}"
    )

    # ── Phase 0: Clean + build page_map ──
    clean_content = heal_page_splits(content)

    if clean_content != content and page_map is not None:
        logger.info("Content was modified by heal_page_splits. Invalidating provided page_map.")
        page_map = None

    if not page_map:
        page_markers = list(re.finditer(r"<!-- Page (\d+) -->", clean_content))
        if page_markers:
            page_map = []
            page_markers.sort(key=lambda m: m.start())
            for i, marker in enumerate(page_markers):
                page_num = int(marker.group(1))
                start_idx = marker.end()
                if i < len(page_markers) - 1:
                    end_idx = page_markers[i + 1].start()
                else:
                    end_idx = len(clean_content)
                page_map.append((start_idx, end_idx, page_num))
            logger.info(f"Constructed page_map from {len(page_markers)} markers.")
        else:
            page_map = [(0, len(clean_content), 1)]

    # Build line map for line number calculation (Global)
    line_starts = [0]
    for i, char in enumerate(clean_content):
        if char == "\n":
            line_starts.append(i + 1)

    def get_line_number(char_index):
        idx = bisect.bisect_right(line_starts, char_index)
        return idx

    # ── Phase 1: Markdown Header Split ──
    sections = _split_by_markdown_headers(clean_content)

    logger.info(
        f"Markdown split produced {len(sections)} section(s) "
        f"(headers: {[s['header'][:40] for s in sections if s['header']]})"
    )

    # ── Phase 1.5: Build section_path (breadcrumb) for each section ──
    _header_stack = []
    for section in sections:
        level = section["level"]
        header = section["header"]
        while _header_stack and _header_stack[-1]["level"] >= level:
            _header_stack.pop()
        if header:
            _header_stack.append({"level": level, "header": header})
        section["section_path"] = " > ".join(h["header"] for h in _header_stack)

    # ── Phase 2: Recursive split oversized sections ──
    final_chunks = []  # list of (chunk_text, global_char_start, section_path)

    for section in sections:
        section_text = section["content"]
        section_start = section["char_start"]
        section_path = section.get("section_path", "")

        section_tokens = encode_string_by_tiktoken(section_text, model_name=tiktoken_model)

        if len(section_tokens) <= max_token_size:
            # Section fits in one chunk
            final_chunks.append((section_text, section_start, section_path))
        else:
            # Section too large — apply recursive character splitting
            sub_chunks = _recursive_split(
                section_text,
                max_token_size,
                overlap_token_size,
                tiktoken_model,
            )
            logger.info(
                f"Section '{section['header'][:30]}' ({len(section_tokens)} tokens) "
                f"split into {len(sub_chunks)} sub-chunks"
            )

            # Find the global char_start for each sub-chunk
            search_offset = 0
            for sub_chunk in sub_chunks:
                pos = _find_chunk_in_content(sub_chunk, section_text, search_offset)
                if pos != -1:
                    global_start = section_start + pos
                    search_offset = pos + max(1, len(sub_chunk) // 2)
                else:
                    global_start = section_start + search_offset
                final_chunks.append((sub_chunk, global_start, section_path))

    # ── Phase 3: Build results with reverse page mapping ──
    results = []
    for chunk_index, (chunk_text, global_start, section_path) in enumerate(final_chunks):
        chunk_tokens = encode_string_by_tiktoken(chunk_text, model_name=tiktoken_model)
        global_end = global_start + len(chunk_text)

        # Reverse-map to page numbers
        page_numbers = _resolve_page_numbers(chunk_text, global_start, global_end, page_map)

        # Inject primary page marker at beginning for LLM context
        primary_page = page_numbers[0]
        final_content = f"<!-- Page {primary_page} -->\n{chunk_text}"

        # Calculate line numbers
        start_line = get_line_number(global_start)
        end_line = get_line_number(global_end)

        results.append(
            {
                "tokens": len(chunk_tokens),
                "content": final_content.strip(),
                "chunk_order_index": chunk_index,
                "page_number": page_numbers,
                "char_index": global_start,
                "start_line": start_line,
                "end_line": end_line,
                "section_path": section_path,
            }
        )

    logger.info(f"Hybrid chunking produced {len(results)} chunks from {len(sections)} sections")

    # Phase 4: MERGE small Chunks with neighbor (min_token_size).
    # Analysis: Phase 1 markdown split aggressively when docs have
    # many short headers (e.g. 1-line subpoenas). Result: 58% chunks
    # <500 chars, retrieval noise. Merge raises small chunks to next
    # respeitando max_token_size.
    if min_token_size and min_token_size > 0 and len(results) > 1:
        merged: list[dict] = []
        i = 0
        while i < len(results):
            cur = results[i]
            # If current chunk is small And there's next, try to merge
            if cur["tokens"] < min_token_size and i + 1 < len(results):
                nxt = results[i + 1]
                combined_tokens = cur["tokens"] + nxt["tokens"]
                if combined_tokens <= max_token_size:
                    # Merge content, sum token counts, and update page and line numbers.
                    merged_content = cur["content"] + "\n\n" + nxt["content"]
                    merged_pages = sorted(set(cur["page_number"] + nxt["page_number"]))
                    cur_path = cur.get("section_path", "")
                    nxt_path = nxt.get("section_path", "")
                    merged_path = cur_path if cur_path else nxt_path
                    merged.append(
                        {
                            "tokens": combined_tokens,
                            "content": merged_content,
                            "chunk_order_index": cur["chunk_order_index"],
                            "page_number": merged_pages,
                            "char_index": cur["char_index"],
                            "start_line": cur["start_line"],
                            "end_line": nxt["end_line"],
                            "section_path": merged_path,
                        }
                    )
                    i += 2  # jump next (already merged)
                    continue
            merged.append(cur)
            i += 1
        # Re-numerar chunk_order_index
        for idx, c in enumerate(merged):
            c["chunk_order_index"] = idx
        if len(merged) < len(results):
            logger.info(
                f"Min-size merge: {len(results)} → {len(merged)} chunks "
                f"(min_token_size={min_token_size})"
            )
        results = merged

    # Phase 5: Mark structural chunks (small, first/last, heading-only).
    # Structural chunks have poor standalone embedding semantics.
    # They are marked so the ingestion pipeline can enrich their embedding
    # with neighbor context and the retrieval pipeline can boost them
    # for structural/meta queries.
    for i, chunk in enumerate(results):
        is_structural = False
        content_stripped = chunk.get("content", "").strip()
        # Remove page markers for length check
        content_no_marker = re.sub(r"<!-- Page \d+ -->", "", content_stripped).strip()
        if len(content_no_marker) < 200:
            is_structural = True
        if i == 0 or i == len(results) - 1:
            if len(content_no_marker) < 400:
                is_structural = True
        if chunk.get("section_path", "") and len(content_no_marker) < 100:
            is_structural = True
        chunk["is_structural"] = is_structural

    # Enrich structural chunks with neighbor context for better embedding.
    # The enriched content goes into _structural_embedding_content.
    for i, chunk in enumerate(results):
        if chunk.get("is_structural"):
            parts = []
            if i > 0:
                prev_content = re.sub(
                    r"<!-- Page \d+ -->", "", results[i - 1].get("content", "")
                ).strip()
                parts.append(prev_content[-300:] if len(prev_content) > 300 else prev_content)
            parts.append(chunk.get("content", ""))
            if i < len(results) - 1:
                next_content = re.sub(
                    r"<!-- Page \d+ -->", "", results[i + 1].get("content", "")
                ).strip()
                parts.append(next_content[:300] if len(next_content) > 300 else next_content)
            chunk["_structural_neighbor_context"] = "\n".join(parts)

    _structural_count = sum(1 for c in results if c.get("is_structural"))
    if _structural_count:
        logger.info(
            f"Structural index: {_structural_count}/{len(results)} chunks marked as structural"
        )

    return results

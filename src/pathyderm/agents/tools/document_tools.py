import logging
import re

from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
    summarize_source_item,
)

from .registry import register_tool
from .utils import _normalize_doc_id, resolve_canonical_doc_id

agent_logger = logging.getLogger("PathRAG_Agent")


@register_tool("read_chunk_detail")
async def _tool_read_chunk_detail(kwargs, rag_instance, memory=None) -> str:
    """
    Read detailed content of a specific document by ID.
    Used when orchestrator needs more detail after seeing search_worker summary.
    """
    doc_id = kwargs.get("doc_id")
    if doc_id is None:
        return "Error: doc_id is required."

    register_source = kwargs.get("_register_source", True)

    doc_id_str = _normalize_doc_id(str(doc_id))

    # Resolve actual document ID from context data if needed
    actual_doc_id, fallback_uuid = resolve_canonical_doc_id(doc_id, memory)

    if not hasattr(rag_instance, "full_docs") or not rag_instance.full_docs:
        return "Document store not initialized."

    try:
        doc = await rag_instance.full_docs.get_by_id(actual_doc_id)
        if not doc and fallback_uuid and fallback_uuid != actual_doc_id:
            doc = await rag_instance.full_docs.get_by_id(fallback_uuid)

        if not doc:
            import asyncio

            from sqlalchemy import text

            from pathyderm.db.orm import engine

            def _fetch_doc_direct():
                with engine.connect() as conn:
                    stmt = text("""
                        SELECT content, meta 
                        FROM rag_documents 
                        WHERE (id::text = :doc_id) 
                           OR (parent_doc_id = :doc_id_int AND :doc_id_int IS NOT NULL) 
                           OR (meta->>'document_id' = :doc_id)
                           OR (meta->>'full_doc_id' = :doc_id)
                        LIMIT 1
                    """)
                    safe_doc_id = str(actual_doc_id)
                    safe_int = int(safe_doc_id) if safe_doc_id.isdigit() else None
                    res = conn.execute(
                        stmt, {"doc_id": safe_doc_id, "doc_id_int": safe_int}
                    ).fetchone()
                    if res:
                        return {"content": res[0], "meta": res[1]}
                    return None

            doc = await asyncio.to_thread(_fetch_doc_direct)

        if not doc:
            return f"Document ID '{doc_id_str}' not found."

    except Exception as e:
        return f"Error reading document: {e!s}"

    content = doc.get("content", "")
    meta = doc.get("meta", {})

    if isinstance(meta, str):
        import json

        try:
            meta = json.loads(meta)
        except:
            meta = {}

    filename = meta.get("filename") or meta.get("doc_id") or "Unknown"

    offset = kwargs.get("offset_chars", 0) or 0
    limit = kwargs.get("limit_chars", 8000) or 8000
    total = len(content)

    if offset >= total:
        return (
            f"Document ID '{doc_id_str}' has no more content at this offset (total={total} chars)."
        )

    page = content[offset : offset + limit]
    has_more = offset + limit < total
    next_offset = offset + limit if has_more else None

    # Hybrid Quote: inject [ln:N] to give positional view to LLM
    # Start counting with the line number corresponding to the offset in the original PDF
    abs_start_line = content[:offset].count("\n") + 1

    _numbered_lines = []
    for _ln_i, _ln_text in enumerate(page.split("\n"), start=abs_start_line):
        if _ln_text.strip():
            _numbered_lines.append(f"[ln:{_ln_i}] {_ln_text}")
        else:
            _numbered_lines.append(_ln_text)
    page_with_lines = "\n".join(_numbered_lines)
    abs_end_line = max(abs_start_line, abs_start_line + len(page.split("\n")) - 1)

    source_page = meta.get("page_number")
    if source_page is None and memory and "retrieved_context_data" in memory.scratchpad:
        mapped_item = memory.scratchpad["retrieved_context_data"].get(str(doc_id).strip())
        if mapped_item:
            source_page = mapped_item.get("page_number") or mapped_item.get("page")

    response = (
        f"[Reading document {filename} | Characters {offset} to {offset + len(page)} of {total}]\n\n"
    )
    response += f'<document id="{doc_id_str}">\n{page_with_lines}\n</document>'

    if has_more:
        response += f"\n\n[... More content available. Use read_chunk_detail(doc_id='{doc_id_str}', offset_chars={next_offset}) to continue ...]"
    else:
        response += "\n\n[... End of document ...]"

    if memory is not None and register_source:
        if "retrieved_context_data" not in memory.scratchpad:
            memory.scratchpad["retrieved_context_data"] = {}
        record = memory.source_registry.add(
            document_id=actual_doc_id,
            full_doc_id=fallback_uuid or actual_doc_id,
            chunk_id=actual_doc_id,
            filename=filename,
            content_preview=page if "page" in locals() else "",
            score=1.0,
            retriever="read_chunk_detail",
            page=source_page,
            start_line=abs_start_line,
            end_line=abs_end_line,
            parent_doc_id=actual_doc_id,
        )
        item = {
            "id": actual_doc_id,
            "citation_id": actual_doc_id,
            "evidence_id": record.evidence_id,
            "content": page if "page" in locals() else "",
            "filename": filename,
            "page_number": source_page,
            "start_line": abs_start_line,
            "end_line": abs_end_line,
        }
        memory.scratchpad["retrieved_context_data"][actual_doc_id] = item
        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []
        if actual_doc_id not in memory.scratchpad["valid_document_ids"]:
            memory.scratchpad["valid_document_ids"].append(actual_doc_id)

        log_citation_event(
            "read_chunk_detail_registered",
            requested_doc_id=doc_id,
            normalized_doc_id=doc_id_str,
            actual_doc_id=actual_doc_id,
            fallback_uuid=fallback_uuid,
            register_source=register_source,
            source=summarize_source_item(item),
        )
    else:
        log_citation_event(
            "read_chunk_detail_prefetch_only",
            requested_doc_id=doc_id,
            normalized_doc_id=doc_id_str,
            actual_doc_id=actual_doc_id,
            fallback_uuid=fallback_uuid,
            register_source=register_source,
            page=source_page,
            start_line=abs_start_line,
            end_line=abs_end_line,
            filename=filename,
        )

    return response


@register_tool("list_documents")
async def _tool_list_documents(rag_instance) -> str:
    if not hasattr(rag_instance, "full_docs") or not rag_instance.full_docs:
        return "No document store available."

    namespace = getattr(rag_instance.full_docs, "namespace", None)
    if not namespace:
        return "Error: The tenant namespace could not be identified."

    import asyncio

    def _run_list():
        from sqlalchemy import text

        from pathyderm.db.orm import engine

        try:
            with engine.connect() as conn:
                # Truncate namespace trailing star if present
                ns_val = namespace[:-1] + "%" if namespace.endswith("_*") else namespace
                op = "LIKE" if namespace.endswith("_*") else "="

                stmt = text(f"""
                    SELECT 
                        COALESCE(meta->>'full_doc_id', meta->>'document_id', parent_doc_id::text, id) as base_id,
                        COALESCE(MAX(meta->>'filename'), MAX(meta->>'doc_id'), MAX(meta->>'source'), 'Unknown') as file_name,
                        SUM(length(content)) as total_size
                    FROM rag_documents 
                    WHERE namespace {op} :ns
                    GROUP BY 1
                    ORDER BY 3 DESC
                    LIMIT 200
                """)
                res = conn.execute(stmt, {"ns": ns_val})

                lines = []
                for row in res.fetchall():
                    doc_id = row._mapping["base_id"]
                    size = row._mapping["total_size"] or 0
                    file_name = row._mapping["file_name"]

                    lines.append(f"- ID: {doc_id} | File: {file_name} | Size (chars): {size}")

                if not lines:
                    return "No documents found in the active repository."

                return "Available documents:\n" + "\n".join(lines)
        except Exception as e:
            agent_logger.error(f"Error in list_documents: {e!s}", exc_info=True)
            return f"Error querying documents: {e!s}"

    return await asyncio.to_thread(_run_list)


@register_tool("inspect_document")
async def _tool_inspect_document(kwargs, rag_instance, memory=None) -> str:
    """Scans the structure of a document with configurable depth (without LLM)."""
    import asyncio

    doc_id = kwargs.get("document_id")
    if doc_id is None:
        return (
            "Error: document_id is required. "
            "Use `list_documents` to discover the available IDs, "
            "or `keyword_search` to search by content."
        )

    register_source = kwargs.get("_register_source", True)

    # Sanitize depth: LLMs sometimes send "\"2\"" instead of 2
    raw_depth = kwargs.get("depth", 2)
    try:
        depth = int(str(raw_depth).strip().strip('"').strip("'"))
    except (ValueError, TypeError):
        depth = 2
    depth = max(1, min(4, depth))

    doc_id_str = _normalize_doc_id(str(doc_id))

    # Solve Catalog ID → Real ID
    actual_doc_id, fallback_uuid = resolve_canonical_doc_id(doc_id, memory)

    # Try reading via native KV storage (full_docs)
    content = None
    filename = "Unknown"

    if hasattr(rag_instance, "full_docs") and rag_instance.full_docs:
        try:
            doc = await rag_instance.full_docs.get_by_id(actual_doc_id)
            if not doc and fallback_uuid and fallback_uuid != actual_doc_id:
                doc = await rag_instance.full_docs.get_by_id(fallback_uuid)
            if doc:
                content = doc.get("content", "") if isinstance(doc, dict) else str(doc)
                if isinstance(doc, dict):
                    filename = doc.get("metadata", {}).get("filename", filename)
        except Exception:
            pass

    # Fallback: direct SQL
    if not content:

        def _fetch_sql():
            from sqlalchemy import text

            from pathyderm.db.orm import engine

            try:
                with engine.connect() as conn:
                    stmt = text("""
                        SELECT content, meta FROM rag_documents 
                        WHERE id::text = :did 
                           OR (parent_doc_id = :did_int AND :did_int IS NOT NULL)
                           OR meta->>'document_id' = :did 
                           OR meta->>'full_doc_id' = :did
                        LIMIT 1
                    """)
                    _did_clean = (
                        actual_doc_id.replace("doc-", "")
                        if actual_doc_id.startswith("doc-")
                        else actual_doc_id
                    )
                    _did_int = int(_did_clean) if _did_clean.isdigit() else None
                    res = conn.execute(stmt, {"did": actual_doc_id, "did_int": _did_int})
                    row = res.fetchone()
                    if not row:
                        return None, None
                    c = row._mapping["content"] or ""
                    m = row._mapping.get("meta", {})
                    if isinstance(m, str):
                        import json

                        try:
                            m = json.loads(m)
                        except:
                            m = {}
                    fn = (
                        m.get("filename", m.get("doc_id", "Unknown"))
                        if isinstance(m, dict)
                        else "Unknown"
                    )
                    return c, fn
            except Exception:
                return None, None

        content, fn = await asyncio.to_thread(_fetch_sql)
        if fn:
            filename = fn

    if not content:
        return f"Document ID '{doc_id}' not found."

    # --- Parsing of document structure ---
    total_chars = len(content)
    lines = content.split("\n")

    sections = []
    counters = [0, 0, 0, 0]

    for i, line in enumerate(lines):
        stripped = line.strip()
        heading_match = re.match(r"^(#{1,4})\s+(.+)$", stripped)

        if heading_match:
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()

            counters[level - 1] += 1
            for j in range(level, 4):
                counters[j] = 0

            coord = "§" + ".".join(str(c) for c in counters[:level] if c > 0)

            line_offset = sum(len(lines[j]) + 1 for j in range(i))

            next_heading_offset = total_chars
            for k in range(i + 1, len(lines)):
                next_match = re.match(r"^(#{1,4})\s+", lines[k].strip())
                if next_match and len(next_match.group(1)) <= level:
                    next_heading_offset = sum(len(lines[m]) + 1 for m in range(k))
                    break

            section_text = content[line_offset:next_heading_offset]

            sections.append(
                {
                    "level": level,
                    "title": title,
                    "coord": coord,
                    "offset": line_offset,
                    "text": section_text,
                }
            )

    # --- Assembling the result based on the depth ---
    result = f"📄 {filename} (doc_id={doc_id}, {total_chars:,} chars)\n"

    if not sections:
        result += "(Document has no detected Markdown headings)\n"
        if depth >= 4:
            result += f"\nPreview:\n{content[:500]}\n"
        return result

    max_heading_level = 1 if depth == 1 else 2

    for sec in sections:
        if sec["level"] > max_heading_level:
            continue
        indent = "  " * (sec["level"] - 1)
        line_entry = f"{indent}[{sec['coord']}] {sec['title']} (offset={sec['offset']})"
        result += f"{line_entry}\n"

        if depth >= 4:
            preview = sec["text"].strip()[:500]
            if preview:
                preview_lines = preview.split("\n")
                indented_preview = "\n".join(f"{indent}  │ {pl}" for pl in preview_lines[:8])
                result += f"{indented_preview}\n"
                if len(sec["text"].strip()) > 500:
                    result += f"{indent}  │ [...continues]\n"

    if depth >= 3:
        bold_terms = re.findall(r"\*\*([^*]{3,80})\*\*", content)
        unique_bolds = list(dict.fromkeys(bold_terms))[:30]
        if unique_bolds:
            result += f"\nKey terms: {', '.join(unique_bolds)}\n"

    result += (
        f"\nUse read_document(document_id='{doc_id}', offset_chars=OFFSET) to read a section."
    )

    if memory is not None and register_source:
        if "retrieved_context_data" not in memory.scratchpad:
            memory.scratchpad["retrieved_context_data"] = {}
        record = memory.source_registry.add(
            document_id=actual_doc_id,
            full_doc_id=fallback_uuid or actual_doc_id,
            chunk_id=actual_doc_id,
            filename=filename,
            content_preview=content[:500] if "content" in locals() and content else "",
            score=1.0,
            retriever="inspect_document",
            page=None,
            parent_doc_id=actual_doc_id,
        )
        item = {
            "id": actual_doc_id,
            "citation_id": actual_doc_id,
            "evidence_id": record.evidence_id,
            "content": content[:8000] if "content" in locals() and content else "",
            "filename": filename,
        }
        memory.scratchpad["retrieved_context_data"][actual_doc_id] = item
        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []
        if actual_doc_id not in memory.scratchpad["valid_document_ids"]:
            memory.scratchpad["valid_document_ids"].append(actual_doc_id)

        log_citation_event(
            "inspect_document_registered",
            requested_doc_id=doc_id,
            normalized_doc_id=doc_id_str,
            actual_doc_id=actual_doc_id,
            fallback_uuid=fallback_uuid,
            register_source=register_source,
            source=summarize_source_item(item),
        )
    else:
        log_citation_event(
            "inspect_document_prefetch_only",
            requested_doc_id=doc_id,
            normalized_doc_id=doc_id_str,
            actual_doc_id=actual_doc_id,
            fallback_uuid=fallback_uuid,
            register_source=register_source,
            filename=filename,
        )

    return result


@register_tool("distill_context")
async def _tool_distill_context(kwargs, rag_instance, global_config, memory=None) -> str:
    """Uses a fast LLM to extract only the relevant snippets from a document with specific focus."""
    doc_id = kwargs.get("document_id")
    foco = kwargs.get("foco")
    offset = kwargs.get("offset_chars", 0) or 0
    limit = kwargs.get("limit_chars", 15000) or 15000

    if not doc_id:
        return "Error: document_id is required."
    if not foco:
        return "Error: foco is required. Specify what to look for in the document."

    doc_id_str = str(doc_id)
    actual_doc_id, fallback_uuid = resolve_canonical_doc_id(doc_id, memory)
    if not hasattr(rag_instance, "full_docs") or not rag_instance.full_docs:
        return "Document store not initialized."

    try:
        doc = await rag_instance.full_docs.get_by_id(actual_doc_id)
        if not doc and fallback_uuid and fallback_uuid != actual_doc_id:
            doc = await rag_instance.full_docs.get_by_id(fallback_uuid)

        if not doc:
            import asyncio

            from sqlalchemy import text

            from pathyderm.db.orm import engine

            def _fetch_doc_direct():
                with engine.connect() as conn:
                    stmt = text("""
                        SELECT content, meta 
                        FROM rag_documents 
                        WHERE (id::text = :doc_id) 
                           OR (parent_doc_id = :doc_id_int AND :doc_id_int IS NOT NULL) 
                           OR (meta->>'document_id' = :doc_id)
                           OR (meta->>'full_doc_id' = :doc_id)
                        LIMIT 1
                    """)
                    safe_doc_id = str(actual_doc_id)
                    safe_int = int(safe_doc_id) if safe_doc_id.isdigit() else None
                    res = conn.execute(
                        stmt, {"doc_id": safe_doc_id, "doc_id_int": safe_int}
                    ).fetchone()
                    if res:
                        return {"content": res[0], "meta": res[1]}

                    stmt_fallback = text(
                        "SELECT content, meta FROM rag_documents WHERE (id::text = :blind_id) OR (parent_doc_id = :blind_int AND :blind_int IS NOT NULL) LIMIT 1"
                    )
                    blind_id = str(doc_id_str)
                    blind_int = int(blind_id) if blind_id.isdigit() else None
                    res_fbox = conn.execute(
                        stmt_fallback, {"blind_id": blind_id, "blind_int": blind_int}
                    ).fetchone()
                    if res_fbox:
                        return {"content": res_fbox[0], "meta": res_fbox[1]}

                    return None

            doc = await asyncio.to_thread(_fetch_doc_direct)

        if not doc:
            return f"Document ID '{doc_id_str}' not found."

        content = doc.get("content", "")
        meta = doc.get("meta", {})

        if isinstance(meta, str):
            import json

            try:
                meta = json.loads(meta)
            except:
                meta = {}

        filename = (
            doc.get("filename") or meta.get("filename") or meta.get("doc_id") or "Unknown"
        )
        chunk = content[offset : offset + limit]

    except Exception as e:
        return f"Logistic error reading document: {e!s}"
    if not chunk or not chunk.strip():
        return f"Document ID '{doc_id}' is empty in the requested range (offset={offset})."

    # 2. Call LLM fast for focused extraction
    try:
        from pathyderm.llm.openai import _get_openai_async_client

        llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}
        provider = str(llm_kwargs.get("provider", "")).lower()
        api_key_val = llm_kwargs.get("api_key")
        base_url_val = llm_kwargs.get("base_url")

        # API key from Settings only (no env var fallbacks)
        if not api_key_val:
            keys_map = global_config.get("keyword_extraction_api_keys", {})
            api_key_val = keys_map.get(provider)

        # Base URL: canonical provider endpoints or inherited from Settings
        if not base_url_val:
            _provider_urls = {
                "openrouter": "https://openrouter.ai/api/v1",
                "deepseek": "https://api.deepseek.com/v1",
                "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "google_oauth": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "deepinfra": "https://api.deepinfra.com/v1/openai",
                "mimo": "https://api.xiaomimimo.com/v1",
                "moonshot": "https://api.moonshot.cn/v1",
                "openai": "https://api.openai.com/v1",
                "openai_oauth": "https://api.openai.com/v1",
            }
            base_url_val = _provider_urls.get(provider)

        # Use fast/cheap model for extraction
        # Priority: keyword_extraction_model > flash model > main model
        distill_model = global_config.get("keyword_extraction_model")
        if distill_model and ":" in distill_model:
            distill_model = distill_model.split(":", 1)[1]  # Remove prefix "openai:gpt-4o-mini"

        if not distill_model:
            main_model = global_config.get("llm_model_name", "")
            # Automatically select the "mini/flash" version of the same provider
            flash_models = {
                "gpt-4o": "gpt-4o-mini",
                "gpt-4.1": "gpt-4.1-mini",
                "claude": "claude-haiku",
                "gemini": "gemini-2.0-flash",
            }
            distill_model = main_model  # fallback: uses the same model
            for prefix, flash in flash_models.items():
                if prefix in str(main_model).lower():
                    distill_model = flash
                    break

        client = _get_openai_async_client(api_key_val, base_url_val, 60.0)

        # Validated extractive prompt (LLMChainExtractor pattern)
        distill_prompt = f"""You are a high-precision information extraction assistant.

TASK: Analyze the document excerpt below and extract ONLY the sentences, paragraphs and data that are relevant to the specified FOCUS.

MANDATORY RULES:
1. PRESERVE THE ORIGINAL TEXT VERBATIM — DO NOT rephrase, DO NOT summarize, DO NOT paraphrase. Copy it exactly as it is.
2. Keep the original Markdown formatting (headings, lists, bold).
3. If no part is relevant to the focus, return only: "[NOTHING RELEVANT FOUND]"
4. Include enough context around each relevant excerpt so that it makes sense on its own.
5. Separate extracted excerpts with "---" if they come from different sections.

EXTRACTION FOCUS: {foco}

DOCUMENT ({filename}, ID: {doc_id}, offset: {offset}):
{chunk}"""

        kwargs = {
            "model": distill_model,
            "messages": [
                {
                    "role": "system",
                    "content": "You extract relevant excerpts from documents while preserving the original text.",
                },
                {"role": "user", "content": distill_prompt},
            ],
            "max_tokens": 4000,
        }

        # Only inject temperature=0 if it is not a reasoning model
        mdl_lower = distill_model.lower()
        if (
            not (mdl_lower.startswith("o") and ("o1" in mdl_lower or "o3" in mdl_lower))
            and "reason" not in mdl_lower
            and "think" not in mdl_lower
            and "flash-lite" not in mdl_lower
        ):
            kwargs["temperature"] = 0.0

        res = await client.chat.completions.create(**kwargs)

        extracted = res.choices[0].message.content or "[NOTHING RELEVANT FOUND]"

        token_original = len(chunk.split())
        token_extracted = len(extracted.split())
        compression_ratio = round((1 - token_extracted / max(token_original, 1)) * 100)

        header = f"## Focused extraction: '{foco}' — {filename} (doc_id={doc_id})\n"
        header += f"Model: {distill_model} | Compression: {compression_ratio}% ({token_original}→{token_extracted} tokens)\n\n"

        return header + f'<document id="{doc_id}">\n{extracted}\n</document>'

    except Exception as e:
        agent_logger.error(f"Error in distill_context: {e!s}", exc_info=True)
        # Fallback: returns truncated raw chunk if LLM fails
        return f"[Fallback - LLM unavailable] First 5000 chars of the document:\n{chunk[:5000]}"


@register_tool("read_document")
async def _tool_read_document(kwargs, rag_instance, memory=None) -> str:
    doc_id = kwargs.get("document_id")
    if doc_id is None:
        return (
            "Error: document_id is required. "
            "Use `list_documents` to discover the available IDs, "
            "or `keyword_search` to search by content."
        )

    register_source = kwargs.get("_register_source", True)

    doc_id_str = _normalize_doc_id(str(doc_id))

    # [RESOLVING FAILED TRAVERSAL]
    # If the ID is a short catalogue numbering (e.g.: 0,1), we decipher the original UUID of the item
    actual_doc_id, fallback_uuid = resolve_canonical_doc_id(doc_id, memory)

    if not hasattr(rag_instance, "full_docs") or not rag_instance.full_docs:
        return "Document store not initialized."

    try:
        # ATTEMPT 1: Read the full document in PathRAG native KV Storage
        doc = await rag_instance.full_docs.get_by_id(actual_doc_id)

        # ATTEMPT 2: Fallback to UUID of the original key if the previous one returns None
        if not doc and fallback_uuid and fallback_uuid != actual_doc_id:
            doc = await rag_instance.full_docs.get_by_id(fallback_uuid)

        if not doc:
            import asyncio

            from sqlalchemy import text

            from pathyderm.db.orm import engine

            def _fetch_doc_direct():
                with engine.connect() as conn:
                    # We search on 3 UUID fronts in Postgres for raw chunks (final fallback)
                    stmt = text("""
                        SELECT content, meta 
                        FROM rag_documents 
                        WHERE (id::text = :doc_id) 
                           OR (parent_doc_id = :doc_id_int AND :doc_id_int IS NOT NULL) 
                           OR (meta->>'document_id' = :doc_id)
                           OR (meta->>'full_doc_id' = :doc_id)
                        LIMIT 1
                    """)
                    safe_doc_id = str(actual_doc_id)
                    safe_int = int(safe_doc_id) if safe_doc_id.isdigit() else None

                    res = conn.execute(
                        stmt, {"doc_id": safe_doc_id, "doc_id_int": safe_int}
                    ).fetchone()

                    if res:
                        return {"content": res[0], "meta": res[1]}

                    # Fallback with blind ID (context index number)
                    stmt_fallback = text("""
                        SELECT content, meta 
                        FROM rag_documents 
                        WHERE (id::text = :blind_id)
                           OR (parent_doc_id = :blind_int AND :blind_int IS NOT NULL)
                        LIMIT 1
                    """)
                    blind_id = str(doc_id_str)
                    blind_int = int(blind_id) if blind_id.isdigit() else None
                    res_fbox = conn.execute(
                        stmt_fallback, {"blind_id": blind_id, "blind_int": blind_int}
                    ).fetchone()

                    if res_fbox:
                        return {"content": res_fbox[0], "meta": res_fbox[1]}
                    return None

            doc = await asyncio.to_thread(_fetch_doc_direct)

        if not doc:
            return f"Error: Document '{doc_id_str}' not found anywhere in either the raw SQL or the semantic repository."

    except Exception as e:
        agent_logger.error(f"[read_document] SQL Fallback error: {e!s}", exc_info=True)
        return f"Critical error in text extraction: {e!s}"

    content = doc.get("content", "")
    meta = doc.get("meta", {})
    if isinstance(meta, str):
        import json

        try:
            meta = json.loads(meta)
        except:
            meta = {}
    filename = doc.get("filename") or meta.get("filename") or meta.get("doc_id") or "Unknown"

    offset = kwargs.get("offset_chars", 0)
    limit = kwargs.get("limit_tokens", 3000) * 4  # rough estimate 4 chars/token
    total = len(content)

    if offset >= total:
        return f"Error: the provided offset_chars={offset} is greater than or equal to the total document size ({total} characters). There is no more data in this direction."

    page = content[offset : offset + limit]
    has_more = offset + limit < total
    next_offset = offset + limit if has_more else None
    abs_start_line = content[:offset].count("\n") + 1
    abs_end_line = max(abs_start_line, abs_start_line + len(page.split("\n")) - 1)

    numbered_page_lines = []
    for _ln_i, _ln_text in enumerate(page.split("\n"), start=abs_start_line):
        if _ln_text.strip():
            numbered_page_lines.append(f"[ln:{_ln_i}] {_ln_text}")
        else:
            numbered_page_lines.append(_ln_text)
    numbered_page = "\n".join(numbered_page_lines)

    source_page = meta.get("page_number")
    if source_page is None and memory and "retrieved_context_data" in memory.scratchpad:
        mapped_item = memory.scratchpad["retrieved_context_data"].get(str(doc_id).strip())
        if mapped_item:
            source_page = mapped_item.get("page_number") or mapped_item.get("page")

    response = f"[Reading entire file | Characters {offset} to {offset + len(page)} of {total} (Total)]\n\n"
    response += f'<document id="{doc_id_str}">\n{page}\n</document>'

    if has_more:
        response += f"\n\n[... End of visible block. The document still has more pages. Use the read_document tool with offset_chars={next_offset} to continue reading ...]"
    else:
        response += "\n\n[... End of file reached ...]"

    if memory is not None and register_source:
        if "retrieved_context_data" not in memory.scratchpad:
            memory.scratchpad["retrieved_context_data"] = {}

        # GUARD: Do not overwrite existing entries that have precise data
        # Entries coming from pathrag_search or read_chunk_detail have start_line
        # pointing to a specific snippet — overwrite them with the entire doc
        # destroys the offset of CitationSidebar → empty highlight.
        # However, entries coming from previous read_document (start_line=1, offset=0)
        # NOT accurate — should be updated when a subsequent reading
        # (offset > 0) brings more relevant content.
        _existing = memory.scratchpad["retrieved_context_data"].get(actual_doc_id)
        # Allow to overwrite ONLY if:
        #   - no previous entry (None)
        #   - previous entry came from another read_document (different offset)
        # Block if entry came from any other tool (pathrag_search, etc.)
        _can_overwrite = _existing is None or _existing.get("_retriever") == "read_document"

        if _can_overwrite:
            record = memory.source_registry.add(
                document_id=actual_doc_id,
                full_doc_id=fallback_uuid or actual_doc_id,
                chunk_id=actual_doc_id,
                filename=filename,
                content_preview=page if "page" in locals() else "",
                score=1.0,
                retriever="read_document",
                page=source_page,
                start_line=abs_start_line,
                end_line=abs_end_line,
                parent_doc_id=actual_doc_id,
            )
            item = {
                "id": actual_doc_id,
                "citation_id": actual_doc_id,
                "evidence_id": record.evidence_id,
                "content": page if "page" in locals() else "",
                "validation_content": numbered_page,
                "filename": filename,
                "page_number": source_page,
                "start_line": abs_start_line,
                "end_line": abs_end_line,
                "_retriever": "read_document",
            }
            memory.scratchpad["retrieved_context_data"][actual_doc_id] = item
            log_citation_event(
                "read_document_registered",
                requested_doc_id=doc_id,
                normalized_doc_id=doc_id_str,
                actual_doc_id=actual_doc_id,
                fallback_uuid=fallback_uuid,
                register_source=register_source,
                source=summarize_source_item(item),
            )
        else:
            agent_logger.debug(
                f"[read_document] Scratchpad already has a precise entry for '{actual_doc_id}' "
                f"(start_line={_existing.get('start_line')}). Not overwriting."
            )
            existing_validation = str(_existing.get("validation_content", "") or "")
            if len(numbered_page) > len(existing_validation):
                _existing["validation_content"] = numbered_page
            log_citation_event(
                "read_document_skipped_overwrite",
                requested_doc_id=doc_id,
                normalized_doc_id=doc_id_str,
                actual_doc_id=actual_doc_id,
                fallback_uuid=fallback_uuid,
                register_source=register_source,
                existing=summarize_source_item(_existing),
                attempted_page=source_page,
                attempted_start_line=abs_start_line,
                attempted_end_line=abs_end_line,
                filename=filename,
            )

        if "valid_document_ids" not in memory.scratchpad:
            memory.scratchpad["valid_document_ids"] = []
        if actual_doc_id not in memory.scratchpad["valid_document_ids"]:
            memory.scratchpad["valid_document_ids"].append(actual_doc_id)
    else:
        log_citation_event(
            "read_document_prefetch_only",
            requested_doc_id=doc_id,
            normalized_doc_id=doc_id_str,
            actual_doc_id=actual_doc_id,
            fallback_uuid=fallback_uuid,
            register_source=register_source,
            page=source_page,
            start_line=abs_start_line,
            end_line=abs_end_line,
            filename=filename,
        )

    return response

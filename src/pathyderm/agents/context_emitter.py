"""
Orchestrator: Context Emitter — Real Context Assembly
=====================================================
Extracted from agent_engine.py (L2507-L2720).

Builds the final `real_context` payload from:
  - memory.scratchpad["retrieved_context_data"]
  - final_citations array
  - final_answer inline IDs ([EX], [id_doc:X])

Includes DB fallback lookup for missing citations.
"""

import json
import logging
import re

from pathyderm.generation.citations.citation_logging import log_citation_event

agent_logger = logging.getLogger("PathRAG_Agent")


def build_real_context(
    retrieved_data: dict,
    final_answer: str,
    final_citations: list,
) -> list[dict]:
    """Assemble the canonical real_context list from scratchpad data + inline citations.

    Args:
        retrieved_data: memory.scratchpad["retrieved_context_data"]
        final_answer: sanitized answer text
        final_citations: citations array from submit_answer

    Returns:
        List of source items for the frontend.
    """
    real_context = []
    already_emitted_ids: set[int] = set()

    # Phase 1: Emit all retrieved items (deduped by Python object identity)
    for key, item in retrieved_data.items():
        item_identity = id(item)
        if item_identity in already_emitted_ids:
            continue
        already_emitted_ids.add(item_identity)

        citation_id = str(item.get("citation_id") or item.get("id") or key)
        real_item = dict(item)
        real_item["citation_id"] = citation_id
        real_item["id"] = citation_id

        # Normalize start_line/end_line: promote from meta → top-level
        _meta = real_item.get("meta") if isinstance(real_item.get("meta"), dict) else {}
        if real_item.get("start_line") is None and _meta.get("start_line") is not None:
            real_item["start_line"] = _meta["start_line"]
        if real_item.get("end_line") is None and _meta.get("end_line") is not None:
            real_item["end_line"] = _meta["end_line"]

        real_context.append(real_item)

    # Phase 2: Collect all referenced IDs (from JSON citations + inline text)
    existing_ids = {str(r.get("id", "")) for r in real_context}

    all_refs: dict[str, str | None] = {}
    for cit in final_citations:
        if isinstance(cit, dict):
            raw_id = cit.get("document_id") or cit.get("id") or cit.get("doc_id")
            if raw_id is not None:
                raw_str = str(raw_id).strip()
                all_refs[raw_str] = cit.get("source") or cit.get("filename")

    # Extract inline [id_doc:XXX] and [EX] tags
    inline_matches = re.finditer(r"\[(?:(id_doc:\s*[a-zA-Z0-9_-]+)|(E\d+))", final_answer)
    for m in inline_matches:
        full_match = m.group(1) or m.group(2)
        raw_str = str(full_match).replace("id_doc:", "").strip()
        if raw_str and raw_str not in all_refs:
            all_refs[raw_str] = None

    # Phase 3: Resolve missing IDs from scratchpad cache or DB
    for doc_id_ref, source_name in all_refs.items():
        if not doc_id_ref or doc_id_ref in existing_ids:
            continue

        cached_item = retrieved_data.get(doc_id_ref)

        # Try stripping "E" prefix for numeric lookups
        if not cached_item and doc_id_ref.startswith("E"):
            stripped_ref = doc_id_ref[1:]
            cached_item = retrieved_data.get(stripped_ref)
            if not cached_item:
                for it in retrieved_data.values():
                    if str(it.get("evidence_id")) == stripped_ref:
                        cached_item = it
                        break

        if cached_item:
            real_content_text = cached_item.get("content", "")
            if not real_content_text:
                real_content_text = cached_item.get("meta", {}).get("description", "")
            start_line_meta = cached_item.get("start_line", 1)
            end_line_meta = cached_item.get("end_line", 1)
            original_id = cached_item.get("id") or cached_item.get("document_id") or doc_id_ref
            fname = cached_item.get("filename") or source_name or "Documento Extraído Diretamente"
        else:
            # DB fallback lookup
            result = _db_fallback_lookup(doc_id_ref, source_name)
            if result is None:
                continue  # Hallucinated or unfetchable
            fname, real_content_text, start_line_meta, end_line_meta, original_id = result

        real_context.append(
            {
                "id": original_id,
                "filename": fname,
                "document_id": original_id,
                "start_line": start_line_meta,
                "end_line": end_line_meta,
                "content": real_content_text,
            }
        )
        existing_ids.add(doc_id_ref)
        log_citation_event(
            "context_emit_added_fallback_source",
            doc_id_ref=doc_id_ref,
            source_name=source_name,
            fallback_used=not bool(cached_item),
            start_line=start_line_meta,
            end_line=end_line_meta,
            filename=fname,
        )

    return real_context


def _db_fallback_lookup(doc_id_ref: str, source_name: str | None) -> tuple | None:
    """Attempt to fetch citation content from DB.
    Returns (fname, content, start_line, end_line, original_id) or None."""
    fname = source_name or "Documento Extraído Diretamente"
    real_content_text = (
        f"O Agente utilizou o documento [{doc_id_ref}] como base para esta citação "
        f"usando ferramentas avançadas."
    )
    start_line_meta = 1
    end_line_meta = 1
    original_id = doc_id_ref

    try:
        from sqlalchemy import text

        from pathyderm.db.orm import engine

        with engine.connect() as conn:
            safe_did = str(doc_id_ref)
            # Strip "doc-" prefix for numeric lookups (parent_doc_id is int)
            bare_did = safe_did.replace("doc-", "") if safe_did.startswith("doc-") else safe_did
            if "_" in bare_did:
                bare_did = bare_did.split("_")[0]
            safe_int = int(bare_did) if bare_did.isdigit() else None

            # Prefer chunks (with start_line) over the full parent document.
            # The parent doc has id='doc-XXXX' with start_line=NULL and 44K+ chars.
            # Chunks have id='doc-XXXX::pN::cM' with start_line set.
            stmt = text("""
                SELECT content, meta 
                FROM rag_documents 
                WHERE (id::text = :did) 
                   OR (id::text = :bare_did)
                   OR (parent_doc_id = :did_int AND :did_int IS NOT NULL) 
                   OR (meta->>'document_id' = :did)
                   OR (meta->>'full_doc_id' = :did)
                ORDER BY 
                    CASE WHEN meta->>'start_line' IS NOT NULL THEN 0 ELSE 1 END,
                    id
                LIMIT 1
            """)
            res = conn.execute(
                stmt, {"did": safe_did, "bare_did": bare_did, "did_int": safe_int}
            ).fetchone()

            if not res:
                stmt_fbox = text("""
                    SELECT content, meta 
                    FROM rag_documents 
                    WHERE (id::text = :blind_id)
                       OR (parent_doc_id = :blind_int AND :blind_int IS NOT NULL)
                    LIMIT 1
                """)
                res = conn.execute(
                    stmt_fbox, {"blind_id": safe_did, "blind_int": safe_int}
                ).fetchone()

            if not res:
                stmt_graph = text("""
                    SELECT COALESCE(data->>'description', data->>'content', 'Tópico do Grafo') as content, 
                           '{}'::jsonb as meta
                    FROM graph_nodes
                    WHERE node_id = :blind_id
                    LIMIT 1
                """)
                try:
                    res = conn.execute(stmt_graph, {"blind_id": safe_did}).fetchone()
                except Exception:
                    pass

            if res:
                content_val = res[0]
                if content_val:
                    real_content_text = content_val
                meta_val = res[1]
                if isinstance(meta_val, str):
                    try:
                        meta_val = json.loads(meta_val)
                    except Exception:
                        meta_val = {}
                elif not isinstance(meta_val, dict):
                    meta_val = {}

                start_line_meta = meta_val.get("start_line", 1)
                end_line_meta = meta_val.get(
                    "end_line", start_line_meta + len(real_content_text.splitlines())
                )
                fname = meta_val.get("filename", fname)
            else:
                agent_logger.warning(
                    f"[Hallucination Defense] Dropping fake inline citation ID: {doc_id_ref}"
                )
                return None

    except Exception as fallback_e:
        agent_logger.warning(
            f"Failed to fetch content for missing DB citation '{doc_id_ref}': {fallback_e}"
        )
        return None

    return fname, real_content_text, start_line_meta, end_line_meta, original_id

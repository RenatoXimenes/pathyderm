"""
[Slice 21] Submit Success Finalizer — Extracted from agent_engine.py (Strangler Fig)

Executed when `submit_answer_found == True`, BEFORE `break` exits
action loop. Responsible for:

1. EventBus: issues `pre_submit` with answer/citations/confidence/valid_doc_ids
   (observers downstream reagem — p.ex. UI trace, analytics).
2. SessionPersistence: `mark_completed(thread_uuid)` — closes session.
3. AutoMemory (Claude Code pattern): persists facts discovered and valid IDs
   within the scope of `namespace` for inheritance between sessions
   `[E0]`, `[id_doc:...]`, `[filename (doc-XXXX)]` BEFORE recording — these
   tags are session-scoped and corrupt future sessions if they leak.
4. Filters integrated-only IDs (parsing noise) before persisting.

Best-effort: failures in any step log warning but do not block the
flow (the answer has already been accepted by the user).
"""

import asyncio
import logging
import re
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


async def finalize_submit_success(
    final_answer: str,
    final_citations: list,
    final_confidence: float,
    memory: Any,
    event_bus: Any,
    session_persistence: Any,
    thread_uuid: str,
    namespace: str,
) -> None:
    """Emite pre_submit + mark_completed + save_namespace_memory. Best-effort."""
    if event_bus:
        event_bus.emit(
            "pre_submit",
            {
                "answer": final_answer or "",
                "citations": final_citations,
                "confidence": final_confidence,
                "valid_document_ids": memory.scratchpad.get("valid_document_ids", []),
            },
        )

    if not session_persistence:
        return

    try:
        await asyncio.to_thread(session_persistence.mark_completed, thread_uuid)
    except Exception as _e:
        agent_logger.warning(f"[SessionPersistence] mark_completed falhou: {_e}")

    # AutoMemory: persists in namespace even if mark_completed fails
    try:
        facts_raw = memory.scratchpad.get("discovered_facts", [])
        facts_to_save: list[str] = []
        for f in facts_raw:
            stripped = re.sub(r"\s*\[E\d+(?:(?:,\s*E\d+)*|(?:\|[^\]]+)?)\]", "", str(f)).strip()
            stripped = re.sub(r"\s*\[id_doc:[^\]]+\]", "", stripped).strip()
            # Also strip rewritten human-readable tags like [filename (doc-XXXX)]
            stripped = re.sub(r"\s*\[[^\]]*\(doc-\d+\)\]", "", stripped).strip()
            if stripped:
                facts_to_save.append(stripped)

        ids_raw = memory.scratchpad.get("valid_document_ids", [])
        ids_to_save = [vid for vid in ids_raw if vid and not str(vid).strip().isdigit()]

        if facts_to_save or ids_to_save:
            await asyncio.to_thread(
                session_persistence.save_namespace_memory,
                namespace,
                facts_to_save,
                ids_to_save,
            )
            agent_logger.info(
                f"[AutoMemory] {len(facts_to_save)} fatos e {len(ids_to_save)} IDs persistidos no namespace '{namespace}'"
            )
    except Exception as _e:
        agent_logger.warning(f"[AutoMemory] Falha ao salvar namespace memory: {_e}")

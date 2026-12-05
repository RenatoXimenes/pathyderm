"""
Session Persistence — Agency session persistence in PostgreSQL.

Inspirado no Claude Code: "Conversations are stored as JSON transcript files on disk.
Each conversation has a unique session ID. You can resume a previous conversation
with --resume <session-id>."

Allows you to save agent checkspoints (scratchpad, facts, valid IDs) and resume
investigations without repeating the work already done.
"""

import json
import logging

from sqlalchemy import text

agent_logger = logging.getLogger("pathrag_agent")


class SessionPersistence:
    """Manages persistence of age sessions in PostgreSQL."""

    def __init__(self, engine):
        self._engine = engine

    def save_checkpoint(
        self,
        thread_uuid: str,
        namespace: str,
        query_original: str,
        scratchpad: dict,
        discovered_facts: list,
        valid_document_ids: list,
        iteration_count: int,
    ) -> None:
        """Save or update the session checkpoint in the bank.

        Upsert: if there is already active session for thread_uuid, update.
        If you don't, you'll create a new one.
        """
        try:
            with self._engine.connect() as conn:
                # Check if there is already active session
                existing = conn.execute(
                    text(
                        "SELECT id FROM agent_sessions WHERE thread_uuid = :tid AND status = 'active' LIMIT 1"
                    ),
                    {"tid": thread_uuid},
                ).fetchone()

                # Sanitiza scratchpad: remove keys internas (_has_used_tools, _search_tools_used)
                # and converts sets → lists for serialization JSON
                clean_scratchpad = {}
                for k, v in scratchpad.items():
                    if k.startswith("_"):
                        continue  # Internal keys do not need to be persisted
                    if isinstance(v, set):
                        clean_scratchpad[k] = list(v)
                    else:
                        clean_scratchpad[k] = v

                scratchpad_json = json.dumps(clean_scratchpad, default=str, ensure_ascii=False)
                facts_json = json.dumps(discovered_facts, default=str, ensure_ascii=False)
                ids_json = json.dumps(valid_document_ids, default=str, ensure_ascii=False)

                if existing:
                    conn.execute(
                        text("""
                            UPDATE agent_sessions 
                            SET scratchpad = CAST(:scratchpad AS jsonb),
                                discovered_facts = CAST(:facts AS jsonb),
                                valid_document_ids = CAST(:ids AS jsonb),
                                iteration_count = :iter,
                                updated_at = NOW()
                            WHERE id = :sid
                        """),
                        {
                            "scratchpad": scratchpad_json,
                            "facts": facts_json,
                            "ids": ids_json,
                            "iter": iteration_count,
                            "sid": existing[0],
                        },
                    )
                else:
                    conn.execute(
                        text("""
                            INSERT INTO agent_sessions 
                                (thread_uuid, namespace, query_original, scratchpad, 
                                 discovered_facts, valid_document_ids, iteration_count)
                            VALUES (:tid, :ns, :query, CAST(:scratchpad AS jsonb), 
                                    CAST(:facts AS jsonb), CAST(:ids AS jsonb), :iter)
                        """),
                        {
                            "tid": thread_uuid,
                            "ns": namespace,
                            "query": query_original,
                            "scratchpad": scratchpad_json,
                            "facts": facts_json,
                            "ids": ids_json,
                            "iter": iteration_count,
                        },
                    )

                conn.commit()
                agent_logger.debug(
                    f"[SessionPersistence] Checkpoint salvo — thread={thread_uuid}, iter={iteration_count}, "
                    f"facts={len(discovered_facts)}, ids={len(valid_document_ids)}"
                )
        except Exception as e:
            agent_logger.warning(f"[SessionPersistence] Falha ao salvar checkpoint: {e}")

    def load_checkpoint(self, thread_uuid: str) -> dict | None:
        """Loads the latest checkpoint of a session.

        Prioridade:
        1. Active session (status='active') — the latest
        2. Recent completed session (status='completed', last 2h) — for cross-message continuation

        Returns:
            dict com keys: scratchpad, discovered_facts, valid_document_ids,
                          iteration_count, query_original, namespace
            or None if there is no eligible session.
        """
        try:
            with self._engine.connect() as conn:
                row = conn.execute(
                    text("""
                        SELECT scratchpad, discovered_facts, valid_document_ids,
                               iteration_count, query_original, namespace
                        FROM agent_sessions 
                        WHERE thread_uuid = :tid 
                          AND (status = 'active' 
                               OR (status = 'completed' AND updated_at > NOW() - INTERVAL '2 hours'))
                        ORDER BY 
                            CASE WHEN status = 'active' THEN 0 ELSE 1 END,
                            updated_at DESC 
                        LIMIT 1
                    """),
                    {"tid": thread_uuid},
                ).fetchone()

                if not row:
                    return None

                return {
                    "scratchpad": row[0]
                    if isinstance(row[0], dict)
                    else json.loads(row[0] or "{}"),
                    "discovered_facts": row[1]
                    if isinstance(row[1], list)
                    else json.loads(row[1] or "[]"),
                    "valid_document_ids": row[2]
                    if isinstance(row[2], list)
                    else json.loads(row[2] or "[]"),
                    "iteration_count": row[3] or 0,
                    "query_original": row[4] or "",
                    "namespace": row[5] or "",
                }
        except Exception as e:
            agent_logger.warning(f"[SessionPersistence] Falha ao carregar checkpoint: {e}")
            return None

    def mark_completed(self, thread_uuid: str) -> None:
        """Mark session as completed (no longer loaded)."""
        try:
            with self._engine.connect() as conn:
                conn.execute(
                    text("""
                        UPDATE agent_sessions 
                        SET status = 'completed', updated_at = NOW()
                        WHERE thread_uuid = :tid AND status = 'active'
                    """),
                    {"tid": thread_uuid},
                )
                conn.commit()
                agent_logger.debug(
                    f"[SessionPersistence] Sessão marcada como completed — thread={thread_uuid}"
                )
        except Exception as e:
            agent_logger.warning(f"[SessionPersistence] Falha ao marcar completed: {e}")

    def mark_abandoned(self, thread_uuid: str) -> None:
        """Mark session as abandoned (timeout or fatal error)."""
        try:
            with self._engine.connect() as conn:
                conn.execute(
                    text("""
                        UPDATE agent_sessions 
                        SET status = 'abandoned', updated_at = NOW()
                        WHERE thread_uuid = :tid AND status = 'active'
                    """),
                    {"tid": thread_uuid},
                )
                conn.commit()
        except Exception as e:
            agent_logger.warning(f"[SessionPersistence] Falha ao marcar abandoned: {e}")

    # =========================================================================
    # Auto-Memory: Persistent Learning by Namespace (Claude Code Pattern)
    # =========================================================================
    def save_namespace_memory(
        self,
        namespace: str,
        discovered_facts: list,
        valid_document_ids: list,
    ) -> None:
        """Saves valuable facts at the namespace level for cross-session reuse.

        Inspired by Claude Code autoMemory: When the agent discovers facts
        important during a session, they are persisted by workspace
        so that future sessions in the same namespace begin with this context.

        Smart merge: semantic dedup by Jaccard (>= 0.7 overlap)
        to avoid redundant facts that differ only in writing.
        """
        if not discovered_facts and not valid_document_ids:
            return

        def _fact_similarity(a: str, b: str) -> float:
            """Dual-metric similarity: max(Jaccard, word containment).

            Pure Jaccard misses near-duplicates where one fact is a subset
            of another with extra qualifiers. Containment catches that.
            """
            wa = set(a.lower().split())
            wb = set(b.lower().split())
            if not wa or not wb:
                return 0.0
            jaccard = len(wa & wb) / len(wa | wb)
            # Containment: what fraction of the shorter fact's words appear in the longer one
            shorter, longer = (wa, wb) if len(wa) <= len(wb) else (wb, wa)
            containment = len(shorter & longer) / len(shorter)
            return max(jaccard, containment)

        def _dedup_facts_semantic(facts: list) -> list:
            """Remove near-duplicate facts using dual-metric similarity >= 0.65."""
            unique = []
            for fact in facts:
                if not isinstance(fact, str) or not fact.strip():
                    continue
                is_dup = False
                for existing in unique:
                    if _fact_similarity(fact, existing) >= 0.65:
                        # Keep the longer (more informative) version
                        if len(fact) > len(existing):
                            unique[unique.index(existing)] = fact
                        is_dup = True
                        break
                if not is_dup:
                    unique.append(fact)
            return unique

        def _normalize_ref_id(raw_id: str) -> str:
            """Normalize reference IDs: strip chunk suffixes, ensure doc- prefix."""
            s = str(raw_id).strip()
            # Strip chunk path (::p1::c0) — store only the parent document ID
            if "::" in s:
                s = s.split("::")[0]
            # Ensure doc- prefix for bare numeric IDs
            if s.isdigit():
                s = f"doc-{s}"
            return s

        try:
            with self._engine.connect() as conn:
                # Checks if memory exists for this namespace
                existing = conn.execute(
                    text("""
                        SELECT id, facts, valid_ids 
                        FROM agent_namespace_memory 
                        WHERE namespace = :ns 
                        LIMIT 1
                    """),
                    {"ns": namespace},
                ).fetchone()

                if existing:
                    # Merge: combines old facts with new (semantic dedup)
                    old_facts = (
                        existing[1]
                        if isinstance(existing[1], list)
                        else json.loads(existing[1] or "[]")
                    )
                    old_ids = (
                        existing[2]
                        if isinstance(existing[2], list)
                        else json.loads(existing[2] or "[]")
                    )

                    all_facts = old_facts + [
                        f for f in discovered_facts if isinstance(f, str) and f.strip()
                    ]
                    merged_facts = _dedup_facts_semantic(all_facts)[-20:]  # Max 20 fatos
                    merged_ids = sorted(
                        set(
                            [_normalize_ref_id(v) for v in old_ids]
                            + [_normalize_ref_id(v) for v in valid_document_ids]
                        )
                    )

                    conn.execute(
                        text("""
                            UPDATE agent_namespace_memory 
                            SET facts = CAST(:facts AS jsonb),
                                valid_ids = CAST(:ids AS jsonb),
                                updated_at = NOW()
                            WHERE id = :mid
                        """),
                        {
                            "facts": json.dumps(merged_facts, default=str, ensure_ascii=False),
                            "ids": json.dumps(merged_ids, default=str, ensure_ascii=False),
                            "mid": existing[0],
                        },
                    )
                else:
                    clean_facts = _dedup_facts_semantic(
                        [f for f in discovered_facts if isinstance(f, str) and f.strip()]
                    )[-20:]
                    clean_ids = sorted(set(_normalize_ref_id(v) for v in valid_document_ids))
                    conn.execute(
                        text("""
                            INSERT INTO agent_namespace_memory (namespace, facts, valid_ids)
                            VALUES (:ns, CAST(:facts AS jsonb), CAST(:ids AS jsonb))
                        """),
                        {
                            "ns": namespace,
                            "facts": json.dumps(clean_facts, default=str, ensure_ascii=False),
                            "ids": json.dumps(clean_ids, default=str, ensure_ascii=False),
                        },
                    )

                conn.commit()
                agent_logger.info(
                    f"[AutoMemory] Memória do namespace '{namespace}' salva — "
                    f"{len(discovered_facts)} fatos, {len(valid_document_ids)} IDs"
                )
        except Exception as e:
            # Table may not exist yet — silent failure
            agent_logger.debug(f"[AutoMemory] Falha ao salvar memória do namespace: {e}")

    def load_namespace_memory(self, namespace: str) -> dict | None:
        """Loads persistent memory from namespace to pre-popular session.

        Returns:
            dict com keys: facts, valid_ids
            or None if there is no saved memory.
        """
        try:
            with self._engine.connect() as conn:
                row = conn.execute(
                    text("""
                        SELECT facts, valid_ids
                        FROM agent_namespace_memory
                        WHERE namespace = :ns
                        LIMIT 1
                    """),
                    {"ns": namespace},
                ).fetchone()

                if not row:
                    return None

                return {
                    "facts": row[0] if isinstance(row[0], list) else json.loads(row[0] or "[]"),
                    "valid_ids": row[1] if isinstance(row[1], list) else json.loads(row[1] or "[]"),
                }
        except Exception as e:
            agent_logger.debug(f"[AutoMemory] Falha ao carregar memória do namespace: {e}")
            return None

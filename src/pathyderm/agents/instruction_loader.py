"""
Instruction Loader — Hierarchical Layer Instructions for Agent.

Inspirado no Claude Code: "Instructions go through a hierarchy: global settings
apply everywhere, then workspace-level settings, then folder-specific settings.
More specific settings override more general ones."

Replaces the unique `domain_guidance` with layers: global → workspace → folder.
"""

import logging

from sqlalchemy import text

agent_logger = logging.getLogger("pathrag_agent")

# Character limit for injected instruction in system prompt (not to consume context window)
_MAX_INSTRUCTION_CHARS = 20000


class InstructionLoader:
    """Loads hierarchical instructions from PostgreSQL."""

    def __init__(self, engine):
        self._engine = engine

    def load_instructions(
        self,
        namespace: str,
        folder_id: str | None = None,
    ) -> list[dict]:
        """Loads active instructions, sorted by hierarchical priority.

        Priority order (lower → larger):
            1. global (scope='global', namespace=NULL)
            2. workspace (scope='workspace', namespace=X)
            3. folder (scope='folder', namespace=X, folder_id=Y)

        Returns:
            List of dicts with keys: id, scope, content, priority
        """
        try:
            with self._engine.connect() as conn:
                # Search instructions of all applicable layers
                query = text("""
                    SELECT id, scope, content, priority
                    FROM agent_instructions
                    WHERE active = TRUE
                      AND (
                          (scope = 'global' AND namespace IS NULL)
                          OR (scope = 'workspace' AND namespace = :ns)
                          OR (scope = 'folder' AND namespace = :ns AND folder_id = :fid)
                      )
                    ORDER BY 
                        CASE scope 
                            WHEN 'global' THEN 0 
                            WHEN 'workspace' THEN 1 
                            WHEN 'folder' THEN 2 
                        END,
                        priority ASC
                """)

                rows = conn.execute(query, {"ns": namespace, "fid": folder_id or ""}).fetchall()

                return [
                    {
                        "id": row[0],
                        "scope": row[1],
                        "content": row[2],
                        "priority": row[3],
                    }
                    for row in rows
                ]
        except Exception as e:
            agent_logger.warning(f"[InstructionLoader] Falha ao carregar instruções: {e}")
            return []

    def merge_instructions(
        self,
        instructions: list[dict],
        max_chars: int = _MAX_INSTRUCTION_CHARS,
    ) -> str:
        """Merge instructions into a single text for injection into the system prompt.

        Respect char limit. If you exceed, truncates global instructions
        first (maintaining the most specific ones that have the highest priority).

        Returns:
            Formatted text ready for injection into system prompt.
        """
        if not instructions:
            return ""

        sections = {"global": [], "workspace": [], "folder": []}
        for inst in instructions:
            scope = inst.get("scope", "global")
            sections.setdefault(scope, []).append(inst["content"])

        parts = []
        if sections["global"]:
            parts.append("## Instruções Globais\n" + "\n".join(sections["global"]))
        if sections["workspace"]:
            parts.append("## Instruções do Workspace\n" + "\n".join(sections["workspace"]))
        if sections["folder"]:
            parts.append("## Instruções da Pasta\n" + "\n".join(sections["folder"]))

        merged = "\n\n".join(parts)

        # Trunca if exceeding the limit, prioritizing to keep folder > workspace > global
        if len(merged) > max_chars:
            # Rebuilds from the most specific to the least, cutting the global if necessary
            truncated_parts = []
            remaining = max_chars

            for scope_key in ["folder", "workspace", "global"]:
                if sections[scope_key]:
                    header = {
                        "folder": "## Instruções da Pasta",
                        "workspace": "## Instruções do Workspace",
                        "global": "## Instruções Globais",
                    }[scope_key]
                    section_text = header + "\n" + "\n".join(sections[scope_key])
                    if len(section_text) <= remaining:
                        truncated_parts.append(section_text)
                        remaining -= len(section_text)
                    elif remaining > 200:
                        truncated_parts.append(
                            section_text[:remaining] + "\n[...instruções truncadas]"
                        )
                        remaining = 0

            merged = "\n\n".join(reversed(truncated_parts))
            agent_logger.info(
                f"[InstructionLoader] Instruções truncadas para {len(merged)}/{max_chars} chars"
            )

        agent_logger.debug(
            f"[InstructionLoader] {len(instructions)} instruções carregadas "
            f"({len(merged)} chars): {[i['scope'] for i in instructions]}"
        )
        return merged

    def add_instruction(
        self,
        scope: str,
        content: str,
        namespace: str | None = None,
        folder_id: str | None = None,
        priority: int = 0,
    ) -> int | None:
        """Add a new instruction.

        Returns:
            ID of the created instruction or None failed.
        """
        if scope not in ("global", "workspace", "folder"):
            agent_logger.warning(f"[InstructionLoader] Scope inválido: {scope}")
            return None

        try:
            with self._engine.connect() as conn:
                result = conn.execute(
                    text("""
                        INSERT INTO agent_instructions (scope, namespace, folder_id, content, priority)
                        VALUES (:scope, :ns, :fid, :content, :priority)
                        RETURNING id
                    """),
                    {
                        "scope": scope,
                        "ns": namespace if scope != "global" else None,
                        "fid": folder_id if scope == "folder" else None,
                        "content": content,
                        "priority": priority,
                    },
                )
                row = result.fetchone()
                conn.commit()
                return row[0] if row else None
        except Exception as e:
            agent_logger.warning(f"[InstructionLoader] Falha ao adicionar instrução: {e}")
            return None

    def remove_instruction(self, instruction_id: int) -> bool:
        """Remove (disable) an instruction by ID."""
        try:
            with self._engine.connect() as conn:
                conn.execute(
                    text("UPDATE agent_instructions SET active = FALSE WHERE id = :iid"),
                    {"iid": instruction_id},
                )
                conn.commit()
                return True
        except Exception as e:
            agent_logger.warning(f"[InstructionLoader] Falha ao remover instrução: {e}")
            return False

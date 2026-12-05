"""
[Slice 16] Prompt Suffix Builder — Extracted from agent_engine.py (Strangler Fig)

Mount the dynamic suffix of the system prompt (fixed prefix + dynamic suffix).
Preserves stable prefix (Claude Code prompt-caching pattern) while
aggregates each iteration:
- Anchor Frame (anti-drift): re-injeta a pergunta original
- Scratchpad summary
- All summary
- Evidence Table (SourceRegistry, ACCE pattern)
- Execution Plan (OpenManus PlanningFlow)
- Final warning "active memory is exclusive to reasoning"

The contract is pure: receives current status → returns string.
Only the prefix is filled; the suffix changes every turn (accepted contract)
by the providers who make automatic prompt caching).
"""

from typing import Any


def build_dynamic_suffix(
    query: str,
    scratchpad_summary: str,
    todos_summary: str,
    memory: Any,
    execution_plan: list | None,
    current_step_index: int,
) -> str:
    """Mount the dynamic suffix that is attached to the fixed system_prompt at each iteration."""
    anchor_reminder = (
        f"\n\n🎯 **ÂNCORA DE OBJETIVO (Anti-Drift):**\n"
        f"A pergunta ORIGINAL do usuário que você deve responder é:\n"
        f"«{query}»\n"
        f"Todas as suas ações devem convergir para responder EXATAMENTE isso. "
        f"Se você perceber que está explorando tangentes não solicitadas, volte ao foco imediatamente.\n"
    )
    suffix = "\n\n<agent-memory>\n" + anchor_reminder + scratchpad_summary
    if todos_summary:
        suffix += "\n" + todos_summary

    # Evidence Table: SourceRegistry → always visible to LLM (Manus ACCE pattern)
    evidence_table = memory.source_registry.to_evidence_table(max_entries=30)
    if evidence_table:
        suffix += "\n" + evidence_table

    # Code-Managed Execution Plan (OpenManus PlanningFlow pattern)
    if execution_plan and current_step_index < len(execution_plan):
        plan_lines = []
        for i, step in enumerate(execution_plan):
            if i < current_step_index:
                plan_lines.append(f"  [✓] Passo {i + 1}: {step}")
            elif i == current_step_index:
                plan_lines.append(f"  [→] Passo {i + 1}: {step}  ← VOCÊ ESTÁ AQUI")
            else:
                plan_lines.append(f"  [ ] Passo {i + 1}: {step}")
        suffix += (
            "\n--- [PLANO DE EXECUÇÃO] ---\n"
            + "\n".join(plan_lines)
            + "\nFOCO: Execute APENAS o passo marcado com [→]. O sistema avançará automaticamente.\n---"
        )

    suffix += "\n[IMPORTANTE: A memória ativa acima é exclusiva para o seu raciocínio. Na resposta final, não a copie ou despeje no usuário. Responda rigorosamente à pergunta inicial.]"
    suffix += "\n</agent-memory>"
    return suffix

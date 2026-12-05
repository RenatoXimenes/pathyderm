"""
[Slice 16] Prompt Suffix Builder — Extracted from agent_engine.py (Strangler Fig)

Builds the dynamic suffix of the system prompt (fixed prefix + dynamic suffix).
Preserves a stable prefix (Claude Code prompt-caching pattern) while
aggregating on each iteration:
- Anchor Frame (anti-drift): re-injects the original question
- Scratchpad summary
- Todos summary
- Evidence Table (SourceRegistry, ACCE pattern)
- Execution Plan (OpenManus PlanningFlow)
- Final warning "active memory is exclusive to reasoning"

The contract is pure: receives current state → returns string.
Only the prefix is cached; the suffix changes every turn (contract accepted
by the providers that do automatic prompt caching).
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
    """Build the dynamic suffix that is attached to the fixed system_prompt at each iteration."""
    anchor_reminder = (
        f"\n\n🎯 **GOAL ANCHOR (Anti-Drift):**\n"
        f"The user's ORIGINAL question that you must answer is:\n"
        f"«{query}»\n"
        f"All your actions must converge toward answering EXACTLY this. "
        f"If you notice you are exploring unrequested tangents, return to the focus immediately.\n"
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
                plan_lines.append(f"  [✓] Step {i + 1}: {step}")
            elif i == current_step_index:
                plan_lines.append(f"  [→] Step {i + 1}: {step}  ← YOU ARE HERE")
            else:
                plan_lines.append(f"  [ ] Step {i + 1}: {step}")
        suffix += (
            "\n--- [EXECUTION PLAN] ---\n"
            + "\n".join(plan_lines)
            + "\nFOCUS: Execute ONLY the step marked with [→]. The system will advance automatically.\n---"
        )

    suffix += "\n[IMPORTANT: The active memory above is exclusively for your reasoning. In the final answer, do not copy it or dump it on the user. Answer the initial question rigorously.]"
    suffix += "\n</agent-memory>"
    return suffix

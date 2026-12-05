"""
[Slice 17] Tool Selector + Shield — Extracted from agent_engine.py (Strangler Fig)

Selects active tools for the current iteration and decides tool_choice.
Apply three layers:

1. Skill filtering + admin disable list (global_config.advanced_config.disabled_tools)
2. Zero-Exploratory-Tool State: removes `read_chunk_detail` from the orchestrator
   (must be delegated to spawn_worker)
3. Conditional injection of WEB_FETCH_SCHEMA
4. Shield in danger zone (iteration >= max_iterations - 1): reduces to
   submit_answer/manage_todos and injects neutral Portuguese completion prompt
   (evita safety filters from Gemma with terms like "CRITICAL")

Regra de tool_choice:
- Default "auto"
- iteration >= 2 and no real tools used → "required" (evita model
  escrever tool call como texto)
- Shield: Always "auto" (Gemini/Google does not support mode=ANY forced)

In-place Mutation: if shield shoots, append completion message in
`messages`. Retorna (active_tools, tool_choice).
"""

import logging
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


def select_tools_and_choice(
    iteration: int,
    max_iterations: int,
    memory: Any,
    global_config: dict,
    skill_filtered_tools: list | None,
    agent_tools_schema: list,
    web_fetch_schema: dict | None,
    messages: list,
    current_tool_tier: str = "full",
) -> tuple[list, str]:
    """Select active_tools and tool_choice for the current iteration.

    If shield activates, apply completion prompt in `messages` in-place.
    `current_tool_tier` comes from the caller (agent_engine) who manages the scaling.
    """
    # [Slice 36] Tool tier filtering — restored from legacy_v1.
    # Instead of sending all 14 tools, filter through the current tier (core=6,
    # Standard=10, full=14). Saving ~3000 tokens/iter in simple queries
    # — critical for small models with limited context.
    from pathyderm.agents.tool_tier import (
        apply_top_k_clamp,
        get_allowed_tools,
    )

    allowed_names = get_allowed_tools(current_tool_tier)
    disabled = global_config.get("advanced_config", {}).get("disabled_tools", [])
    source_tools = skill_filtered_tools if skill_filtered_tools else agent_tools_schema
    base_tools = [
        t
        for t in source_tools
        if t["function"]["name"] in allowed_names and t["function"]["name"] not in disabled
    ]

    # Graph mode gating: remove pathrag_search when user disabled the "Grafo" toggle.
    # The agent will only have rag_search (vector+BM25) for retrieval.
    if not global_config.get("graph_mode", True):
        base_tools = [t for t in base_tools if t["function"]["name"] != "pathrag_search"]

    # Dynamic Top-K Schema Injection: rewrites default/description of param top_k
    # Pro effective roof configured by the user (legacy_v1:3618-3629).
    retrieval_top_k = global_config.get("retrieval_top_k", 15)
    base_tools = apply_top_k_clamp(base_tools, retrieval_top_k)

    active_tools = [t for t in base_tools if t["function"]["name"] != "read_chunk_detail"]

    if web_fetch_schema is not None and "web_fetch" not in disabled:
        if not any(t["function"]["name"] == "web_fetch" for t in active_tools):
            active_tools.append(web_fetch_schema)

    tool_choice = "auto"
    has_used_tools = memory.scratchpad.get("_has_used_tools", False)
    if not has_used_tools and iteration >= 2:
        tool_choice = "required"

    # P0 Fix #2: Single flag shielding — avoid double-trigger
    if iteration >= max_iterations - 1 and not memory.scratchpad.get("shield_activated"):
        memory.scratchpad["shield_activated"] = True
        agent_logger.warning(
            f"Iteração {iteration} atingiu zona de perigo. Acionando Blindagem de Redirecionamento (Submit-Only)."
        )
        active_tools = [
            t
            for t in agent_tools_schema
            if t["function"]["name"] in ("submit_answer", "manage_todos")
        ]
        # Gemini/Google does not support mode=ANY → uses "auto" + prompt pressure
        tool_choice = "auto"
        messages.append(
            {
                "role": "user",
                "content": (
                    "Você atingiu o limite de iterações disponíveis. "
                    "Por favor, finalize sua investigação agora usando a ferramenta 'submit_answer' "
                    "com base nas informações já coletadas no seu Scratchpad. "
                    "Se não encontrou dados suficientes, informe isso claramente na resposta "
                    "e indique baixa confiança. Ferramentas de busca não estão mais disponíveis nesta rodada."
                ),
            }
        )

    return active_tools, tool_choice

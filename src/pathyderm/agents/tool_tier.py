"""
[Slice 36] Tool Tier + Dynamic Escalation — latent intelligence.

Instead of sending 14 tools (~5800 tok) on every iteration, it starts in CORE
(6 tools, ~2800 tok) and **lets the progress itself climb when needed**.

    CORE     (~3200 tok, 8 tools):  pathrag_search, rag_search, keyword_search,
                                    record_findings, submit_answer, read_document,
                                    run_python, grep_search_db
    STANDARD (~4600 tok, 11 tools): + inspect_document,
                                    list_documents, read_chunk_detail
    FULL     (~5400 tok, 14 tools): + spawn_worker, sql_query,
                                    intuition_exploration

## Tier decision — no query classifier

The hardcoded-signal classifier was **removed** (it did not work outside of
its hardcoded language). The latent rule is simple:

- **Always starts in CORE**. The absolute majority of the queries resolve with
  the 6 basic tools.
- **If the 1st search needs explicit grep/inspect** → LLM asks for tool,
  dispatcher sees tool request out of the tier → `escalate_tier_if_needed`
  climbs automatically.
- **If iter ≥3 and 0 extracted facts** → rises a level (the agent is stuck).

This is ~zero manual heuristics and respects the user in any language:
The signal is agent behavior, not regex on the query.

## Downgrade by Model Size

Models <12B do not support run_python/sql_query (they truncate or hallucinate the
call). Downgrade FULL→STANDARD maintained via the server's `est_params_b`
probe (single source of truth).
"""

import contextlib
import logging

agent_logger = logging.getLogger("PathRAG_Agent")


TOOL_TIER_CORE: frozenset[str] = frozenset(
    {
        "pathrag_search",
        "rag_search",
        "keyword_search",
        "grep_search_db",
        "record_findings",
        "submit_answer",
        "read_document",
        "run_python",
    }
)
TOOL_TIER_STANDARD_EXTRA: frozenset[str] = frozenset(
    {
        "inspect_document",
        "list_documents",
        "read_chunk_detail",
    }
)
TOOL_TIER_ADVANCED_EXTRA: frozenset[str] = frozenset(
    {
        "spawn_worker",
        "sql_query",
        "intuition_exploration",
    }
)
TOOL_TIER_STANDARD: frozenset[str] = TOOL_TIER_CORE | TOOL_TIER_STANDARD_EXTRA
TOOL_TIER_FULL: frozenset[str] = TOOL_TIER_STANDARD | TOOL_TIER_ADVANCED_EXTRA


def classify_tool_tier(query: str) -> str:
    """Initial Tier — always "core". The scaling is by loop progress."""
    return "core"


def escalate_tier_if_needed(
    current_tier: str,
    iteration: int,
    discovered_facts_count: int,
    last_tool_attempt: str | None = None,
) -> str:
    """Scale the tier based on loop progress.

    - If iter ≥3 and 0 facts → rises a level
    - If the LLM tried a higher-tier tool → climbs to that tool's tier
    """
    new_tier = current_tier

    # Rule #1: iter ≥3 without facts → scale a level
    if iteration >= 3 and discovered_facts_count == 0:
        if current_tier == "core":
            new_tier = "standard"
            agent_logger.info(
                f"[ToolTier] Escalation CORE→STANDARD at iteration {iteration} "
                f"(0 facts discovered, unlocking grep/inspect/list)"
            )
        elif current_tier == "standard":
            new_tier = "full"
            agent_logger.info(
                f"[ToolTier] Escalation STANDARD→FULL at iteration {iteration} "
                f"(0 facts discovered, unlocking spawn_worker/sql/python)"
            )

    # Rule #2: LLM asked for a higher-tier tool — scale to that tool's tier
    if iteration >= 1 and new_tier != "full" and last_tool_attempt:
        if new_tier == "core" and last_tool_attempt in TOOL_TIER_STANDARD_EXTRA:
            new_tier = "standard"
            agent_logger.info(
                f"[ToolTier] Escalation CORE→STANDARD (agent tried '{last_tool_attempt}')"
            )
        elif last_tool_attempt in TOOL_TIER_ADVANCED_EXTRA:
            new_tier = "full"
            agent_logger.info(f"[ToolTier] Escalation →FULL (agent tried '{last_tool_attempt}')")

    return new_tier


def downgrade_if_small_model(tier: str, provider: str, model_name: str, est_params_b: float) -> str:
    """Lowers FULL→STANDARD for models <12B (they truncate/hallucinate run_python/sql).

    Single Source of Truth: Server Probe `est_params_b` (preflight.py
    already does the `/v1/models` probe of llama.cpp/vLLM and exposes real `n_params`).
    No fallback by name — that was legacy from when the probe did not exist; now the
    probe always runs on OpenAI-compatible providers.
    """
    if tier != "full" or est_params_b <= 0 or est_params_b >= 12:
        return tier
    agent_logger.warning(
        f"[ToolTier] Downgrade FULL→STANDARD: model ~{est_params_b}B "
        f"(<12B) does not reliably support run_python/sql_query."
    )
    return "standard"


def get_allowed_tools(tier: str) -> frozenset[str]:
    if tier == "core":
        return TOOL_TIER_CORE
    if tier == "standard":
        return TOOL_TIER_STANDARD
    return TOOL_TIER_FULL


def apply_top_k_clamp(tool_schemas: list[dict], retrieval_top_k: int) -> list[dict]:
    """Rewrites `default` and `description` of param top_k in schemas — schema
    Deep-copied not to mutate global AGENT_TOOLS_SCHEMA.
    """
    import copy

    out = copy.deepcopy(tool_schemas)
    for tool_def in out:
        fn = tool_def.get("function", {})
        props = fn.get("parameters", {}).get("properties", {}) or {}
        if "top_k" in props:
            current_default = props["top_k"].get("default", 10)
            props["top_k"]["default"] = min(current_default, retrieval_top_k)
            props["top_k"]["description"] = (
                f"Number of results to return (default {min(10, retrieval_top_k)}, "
                f"max {retrieval_top_k}). Higher = broader but slower."
            )
    return out


def inject_dynamic_tool_guides(system_prompt: str, active_tool_names: set[str]) -> str:
    """Replace `[[DYNAMIC_TOOL_GUIDES_PLACEHOLDER]]` with Active Tools Guides
    + Hints of DEFERRED tools (exist but are not in the current tier).

    Tool Deferral Pattern (inspired by Claude-Code):
    - Active Tools: Full Guide (as today)
    - Deferred Tools: name + one-liner → model knows they exist and can
      try to call them, which triggers self-scalation via escalate_tier_if_needed.
    """
    if "[[DYNAMIC_TOOL_GUIDES_PLACEHOLDER]]" not in system_prompt:
        return system_prompt

    from pathyderm.lib.prompts import AGENT_TOOL_GUIDES, AGENT_TOOL_HINTS

    # Section 1: Full guides of active tools
    dynamic_guide = AGENT_TOOL_GUIDES.get("_PREAMBLE", "")
    for t_name in active_tool_names:
        if guide := AGENT_TOOL_GUIDES.get(t_name):
            dynamic_guide += f"\n{guide}\n"

    # Section 2: Deferred tools — name + one-liner (without schema)
    deferred_lines = []
    for t_name, hint in AGENT_TOOL_HINTS.items():
        if t_name not in active_tool_names:
            deferred_lines.append(f"- `{t_name}`: {hint}")

    if deferred_lines:
        dynamic_guide += "\n\n## Additional Available Tools\n"
        dynamic_guide += (
            "The tools below exist but are not loaded in this iteration. "
            "If you need one, call it by name — it will be activated automatically.\n"
        )
        dynamic_guide += "\n".join(deferred_lines)
        dynamic_guide += "\n"

    return system_prompt.replace("[[DYNAMIC_TOOL_GUIDES_PLACEHOLDER]]", dynamic_guide)


def clamp_tool_args_top_k(t_args: dict, retrieval_top_k: int) -> dict:
    """Clampeia top_k maximum configured by the user. Defense against LLM
    which hallucinates top_k=50 ignoring schema description.
    """
    if t_args.get("top_k"):
        with contextlib.suppress(ValueError, TypeError):
            t_args["top_k"] = min(int(t_args["top_k"]), retrieval_top_k)
    return t_args

import os

from pathyderm.agents.utils import (
    _microcompact,
    _protect_tool_invariants,
    _prune_old_tool_outputs,
)
from pathyderm.lib.utils import logger as agent_logger


def manage_overflow(messages: list[dict], model_name: str, provider: str) -> tuple[list[dict], int]:
    """
    Executes context window estimation and applies MicroCompact v2 and OverflowGuard.
    Returns the aggressively pruned `messages` array and the new `last_turn_idx`.
    """
    # Estimates context usage and adjusts pruning limits dynamically.
    _total_context_chars = sum(len(str(m)) for m in messages)
    _model_lower = (model_name or "").lower()

    # Dynamic context window from LiteLLM registry (with safe fallback to heuristics)
    _est_context_tokens = int(os.getenv("MAX_TOKENS", 0))
    if _est_context_tokens <= 0:
        _est_context_tokens = 128000  # default
        try:
            from pathyderm.llm.litellm_data import litellm_get_context_window

            _litellm_ctx = litellm_get_context_window(provider, model_name, default=0)
            if _litellm_ctx > 0:
                _est_context_tokens = _litellm_ctx
        except Exception:
            pass
        # Fallback: original heuristics if LiteLLM didn't find the model
        if _est_context_tokens == 128000:
            if any(k in _model_lower for k in ["gemini", "llama-4"]):
                _est_context_tokens = 1000000
            elif any(k in _model_lower for k in ["gpt-4.1", "claude"]):
                _est_context_tokens = 200000
            elif any(k in _model_lower for k in ["deepseek", "mistral"]):
                _est_context_tokens = 64000
            elif not any(k in _model_lower for k in ["gpt-4o", "qwen3"]):
                _est_context_tokens = 32000

    _est_context_window_chars = int(_est_context_tokens * 2.5)
    _context_usage_pct = _total_context_chars / _est_context_window_chars

    # --- OVERFLOW GUARD (context overflow guard pattern) ---
    _est_tokens = int(_total_context_chars / 2.5)
    _max_output_reserve = 4096  # LLM output reserved tokens
    _overflow_buffer = 2000  # safety margin
    _usable_tokens = int(_est_context_window_chars / 2.5) - _max_output_reserve - _overflow_buffer

    # --- MICROCOMPACT V2 (Nanobot pattern) ---
    messages = _microcompact(messages)

    # Recalculate POST-compacting estimates
    _total_context_chars = sum(len(str(m)) for m in messages)
    _context_usage_pct = _total_context_chars / _est_context_window_chars
    _est_tokens = int(_total_context_chars / 2.5)

    if _est_tokens >= _usable_tokens:
        agent_logger.warning(
            f"[OverflowGuard] PROACTIVE — {_est_tokens:,} tokens >= {_usable_tokens:,} usable. "
            f"Compaction de emergência ANTES de chamar o LLM."
        )
        messages = _prune_old_tool_outputs(messages, max_tool_tokens=8000, preserve_tail=4)
        messages = _protect_tool_invariants(
            messages, max_chars=int(_est_context_window_chars * 0.6)
        )

        _total_context_chars = sum(len(str(m)) for m in messages)
        _context_usage_pct = _total_context_chars / _est_context_window_chars

    # If use > 85%, run by budget + invariant protection
    if _context_usage_pct > 0.85:
        agent_logger.warning(
            f"[AutoCompaction] Contexto em {_context_usage_pct:.0%} ({_total_context_chars:,} chars / {_est_context_window_chars:,} est.). Pruning AGRESSIVO ativado."
        )
        _dynamic_max_tool_tokens = 15000
        _dynamic_max_chars = int(_est_context_window_chars * 0.75)
    elif _context_usage_pct > 0.60:
        _dynamic_max_tool_tokens = 25000
        _dynamic_max_chars = int(_est_context_window_chars * 0.85)
    else:
        _dynamic_max_tool_tokens = 30000
        _dynamic_max_chars = 90000

    # --- PRUNING by budget + TOOL INVARIANTS PROTECTION ---
    messages = _prune_old_tool_outputs(
        messages, max_tool_tokens=_dynamic_max_tool_tokens, preserve_tail=6
    )
    messages = _protect_tool_invariants(messages, max_chars=_dynamic_max_chars)

    last_turn_idx = len(messages)
    return messages, last_turn_idx

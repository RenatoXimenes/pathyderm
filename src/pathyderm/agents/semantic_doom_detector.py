"""
[Slice 40] Semantic Doom Loop Detector — detects repetitive thinking of LLM.

Complements the Worker Doom Loop (worker_resilience.py), which only detects
Identical `tool_name + args`. Here we detect the MENTAL loop — LLM generates
similar content in successive iterations.

## Two layers + Jaccard similarity (tolera short paraphrase)

- **Lady 1 — Consecutive**: 3 consecutive thoughts with similarity
  ≥0.85 → break. Covers the pattern "model rewrites the same phrase 3x followed
  trocando 1-2 palavras".

- **Layer 2 — Sliding window**: if ≥3 of the last 5 thoughts are
  similar to each other (Jaccard ≥0.85) → break. Copper loop interspersed by
  empty answers or tool calls.

Why Jaccard and not hash? Small models rarely repeat literally
— paraphrase 1-2 words ("question" vs "original question")
failed in these cases (observed in thread 91aba832). Jaccard similarity ≥0.85 over
signature of 15 initial tokens tolerates superficial variation without confusing
com thoughts genuinamente diferentes.
"""

import logging
import re
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")

_WINDOW_SIZE = 5
_WINDOW_THRESHOLD = 3  # >= 3 thoughts similares na janela → break
_SIMILARITY_THRESHOLD = 0.85  # Jaccard ≥0.85 = "mesma thought"


def _thought_signature(content: str) -> frozenset[str]:
    """Set of alphanumeric tokens ≥3 chars of the first 30 tokens.

    Set (not sequence) because order matters little to mental loop
    — what matters is the vocabulary of thought. First 30 tokens capture
    the "theme" without diluting with finalization variations.
    """
    if not content:
        return frozenset()
    lower = content.lower()
    tokens = re.findall(r"[\wÀ-ÿ]{3,}", lower)
    return frozenset(tokens[:30])


def _jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    return inter / union if union else 0.0


def detect_semantic_doom(memory: Any, message_content: str | None) -> bool:
    """Update detectors and return True if any layer fires break.

    Muta `memory.scratchpad`:
      - `_last_thought_sig`: signature of the last thought
      - `_semantic_doom_count`: similar lengthts consecutive counter (Laundry 1)
      - `_thought_window_sigs`: List of latest N signatures (Laundry 2)
    """
    if not message_content:
        memory.scratchpad["_semantic_doom_count"] = 0
        return False

    current_sig = _thought_signature(message_content)
    if not current_sig:
        memory.scratchpad["_semantic_doom_count"] = 0
        return False

    preview_text = message_content.strip()[:120]

    # Layer 1: CONSECUTIVE hits (similarity Jaccard ≥ threshold)
    last_sig_list = memory.scratchpad.get("_last_thought_sig") or []
    last_sig = frozenset(last_sig_list)
    consec_count = memory.scratchpad.get("_semantic_doom_count", 0)

    similar_to_prev = _jaccard(current_sig, last_sig) >= _SIMILARITY_THRESHOLD

    if similar_to_prev:
        consec_count += 1
        memory.scratchpad["_semantic_doom_count"] = consec_count
        if consec_count == 2:
            agent_logger.warning(
                f"[SemanticDoom] Pensamento similar consecutivo (2x): {preview_text!r}..."
            )
        elif consec_count >= 3:
            agent_logger.error(
                f"[SemanticDoom] Loop mental consecutivo ({consec_count}x). Forçando saída."
            )
            return True
    else:
        memory.scratchpad["_semantic_doom_count"] = 0

    memory.scratchpad["_last_thought_sig"] = list(current_sig)

    # Layer 2: Slider window (counts how many of the last N are similar to the current one)
    window = memory.scratchpad.get("_thought_window_sigs", [])
    window.append(list(current_sig))
    if len(window) > _WINDOW_SIZE:
        window = window[-_WINDOW_SIZE:]
    memory.scratchpad["_thought_window_sigs"] = window

    if len(window) >= _WINDOW_THRESHOLD:
        # Count how many of the thoughts in the window are similar to the current
        similar_count = sum(
            1
            for past_sig in window
            if _jaccard(current_sig, frozenset(past_sig)) >= _SIMILARITY_THRESHOLD
        )
        if similar_count >= _WINDOW_THRESHOLD:
            agent_logger.error(
                f"[SemanticDoom/Window] {similar_count} thoughts similares nas últimas "
                f"{len(window)} iters (Jaccard ≥{_SIMILARITY_THRESHOLD}). Forçando saída. "
                f"Thought: {preview_text!r}..."
            )
            return True

    return False

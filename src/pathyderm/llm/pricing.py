"""
LLM Pricing — cost calculation (Decimal, NEVER float).

Price table per (provider, model) loaded with YAML (to be created in PR 9).
Manual upgrade when providing changes price.

Uso:
    from pathyderm.llm.pricing import compute_cost
    cost: Decimal = compute_cost("openai", "gpt-4o-mini", input_tokens=100, output_tokens=50)
"""

from __future__ import annotations

import logging
from decimal import Decimal

logger = logging.getLogger(__name__)


# Prices in USD per 1M of tokens. Snapshot 2026-05.
# Source: official documentation of suppliers.
# Update when providing change pricing.
_PRICES_PER_1M: dict[tuple[str, str], dict[str, Decimal]] = {
    # OpenAI
    ("openai", "gpt-4o-mini"): {
        "input": Decimal("0.15"),
        "output": Decimal("0.60"),
    },
    ("openai", "gpt-4o"): {
        "input": Decimal("2.50"),
        "output": Decimal("10.00"),
    },
    # Gemini
    ("gemini", "gemini-2.5-flash"): {
        "input": Decimal("0.10"),
        "output": Decimal("0.40"),
    },
    # DeepSeek
    ("deepseek", "deepseek-chat"): {
        "input": Decimal("0.14"),
        "output": Decimal("0.28"),
    },
    # OpenRouter (various by model; only common snapshot)
    ("openrouter", "google/gemini-2.5-flash"): {
        "input": Decimal("0.10"),
        "output": Decimal("0.40"),
    },
}


def compute_cost(
    provider: str, model: str, input_tokens: int, output_tokens: int
) -> Decimal | None:
    """Calculates total cost in USD.

    Returns:
        Decimal(USD) or None if price unknown (logged as warning).
    """
    key = (provider, model)
    prices = _PRICES_PER_1M.get(key)
    if prices is None:
        logger.warning("Preço desconhecido para %s/%s; cost_usd=None", provider, model)
        return None

    input_cost = (Decimal(input_tokens) / Decimal(1_000_000)) * prices["input"]
    output_cost = (Decimal(output_tokens) / Decimal(1_000_000)) * prices["output"]
    return input_cost + output_cost

_PROVIDER_MAP: dict[str, str] = {
    "openrouter": "openrouter",
    "deepseek": "deepseek",
    "mimo": "mimo",
    "moonshot": "moonshot",
    "gpt-": "openai",
    "o1": "openai",
    "o3": "openai",
    "gemini": "gemini",
}


def resolve_provider(model_name: str, explicit_provider: str | None = None) -> str:
    """
    Resolves the LLM provider based on explicit configuration or model name heuristics.
    """
    provider = str(explicit_provider or "").lower().strip()
    if provider and provider != "custom":
        return provider

    name_lower = str(model_name or "").lower()
    for key, val in _PROVIDER_MAP.items():
        if key in name_lower:
            return val

    return provider or "unknown"

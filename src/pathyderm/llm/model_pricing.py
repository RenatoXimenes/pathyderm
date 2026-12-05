BASE_PRICING = {
    "gpt-5.4": {"input": 2.50, "output": 15.00},
    "gpt-5.4-mini": {"input": 0.75, "output": 4.50},
    "gpt-5.4-nano": {"input": 0.20, "output": 1.25},
    "gpt-5.4-pro": {"input": 30.00, "output": 180.00},
    "gpt-5.2": {"input": 1.75, "output": 14.00},
    "gpt-5.2-pro": {"input": 21.00, "output": 168.00},
    "gpt-5.1": {"input": 1.25, "output": 10.00},
    "gpt-5": {"input": 1.25, "output": 10.00},
    "gpt-5-mini": {"input": 0.25, "output": 2.00},
    "gpt-5-nano": {"input": 0.05, "output": 0.40},
    "gpt-5-pro": {"input": 15.00, "output": 120.00},
    "gpt-4.1": {"input": 2.00, "output": 8.00},
    "gpt-4.1-mini": {"input": 0.40, "output": 1.60},
    "gpt-4.1-nano": {"input": 0.10, "output": 0.40},
    "gpt-4o": {"input": 2.50, "output": 10.00},
    "gpt-4o-mini": {"input": 0.15, "output": 0.60},
    "o4-mini": {"input": 1.10, "output": 4.40},
    "o3": {"input": 2.00, "output": 8.00},
    "o3-mini": {"input": 1.10, "output": 4.40},
    "o3-pro": {"input": 20.00, "output": 80.00},
    "o1": {"input": 15.00, "output": 60.00},
    "o1-mini": {"input": 1.10, "output": 4.40},
    "o1-pro": {"input": 150.00, "output": 600.00},
    "gpt-4o-2024-05-13": {"input": 5.00, "output": 15.00},
    "gpt-4-turbo-2024-04-09": {"input": 10.00, "output": 30.00},
    "gpt-4-0125-preview": {"input": 10.00, "output": 30.00},
    "gpt-4-1106-preview": {"input": 10.00, "output": 30.00},
    "gpt-4-1106-vision-preview": {"input": 10.00, "output": 30.00},
    "gpt-4-0613": {"input": 30.00, "output": 60.00},
    "gpt-4-0314": {"input": 30.00, "output": 60.00},
    "gpt-4-32k": {"input": 60.00, "output": 120.00},
    "gpt-3.5-turbo": {"input": 0.50, "output": 1.50},
    "gpt-3.5-turbo-0125": {"input": 0.50, "output": 1.50},
    "gpt-3.5-turbo-1106": {"input": 1.00, "output": 2.00},
    "gpt-3.5-turbo-0613": {"input": 1.50, "output": 2.00},
    "gpt-3.5-0301": {"input": 1.50, "output": 2.00},
    "gpt-3.5-turbo-instruct": {"input": 1.50, "output": 2.00},
    "gpt-3.5-turbo-16k-0613": {"input": 3.00, "output": 4.00},
    "davinci-002": {"input": 2.00, "output": 2.00},
    "babbage-002": {"input": 0.40, "output": 0.40},
    "gemini-2.5-flash": {"input": 0.05, "output": 0.40},
    "gemini-2.0-flash": {"input": 0.05, "output": 0.40},
}


def get_model_cost_rates(model_name: str, pricing_dict: dict) -> tuple[float, float]:
    """
    Returns (input_cost_per_m, output_cost_per_m) for a given model.

    Lookup order:
      1. User-configured pricing_dict (merged with BASE_PRICING)
      2. LiteLLM community database (~2600 models, cached 24h)
      3. Hardcoded fallbacks for common model families
    """
    if not model_name:
        return 0.0, 0.0

    model_lower = model_name.lower()
    sorted_keys = sorted(pricing_dict.keys(), key=len, reverse=True)
    for key in sorted_keys:
        if key.lower() in model_lower:
            price_config = pricing_dict[key]
            input_cost_per_m = float(price_config.get("input", 0))
            output_cost_per_m = float(price_config.get("output", 0))
            return input_cost_per_m, output_cost_per_m

    # Fallback: LiteLLM community database
    try:
        from pathyderm.llm.litellm_data import litellm_get_pricing

        # Infer provider from model name for better lookup
        _provider = ""
        if model_lower.startswith(("gpt-", "o1", "o3", "o4", "davinci", "babbage")):
            _provider = "openai"
        elif "claude" in model_lower:
            _provider = "anthropic"
        elif "gemini" in model_lower:
            _provider = "gemini"
        elif "deepseek" in model_lower:
            _provider = "deepseek"
        result = litellm_get_pricing(_provider, model_name)
        if result:
            return result
    except Exception:
        pass  # Silently degrade — litellm_data is optional

    # Hardcoded fallback for common model families
    if "gpt-4o-mini" in model_lower:
        return 0.15, 0.60
    elif "flash" in model_lower or "nano" in model_lower:
        return 0.05, 0.40

    return 0.0, 0.0

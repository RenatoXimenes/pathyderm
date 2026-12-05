import json
import os
from typing import ClassVar

from pydantic import BaseModel


class ModelInfo(BaseModel):
    id: str
    name: str
    description: str | None = None
    context_window: int = 128000  # Default context window
    max_output_tokens: int = 4096
    supports_vision: bool = False
    supports_function_calling: bool = True
    reasoning_type: str = "instruct"  # "instruct" | "native" | "hybrid"
    output_vector_size: int | None = None
    oauth_compatible: bool = False


class ProviderInfo(BaseModel):
    id: str
    name: str
    description: str | None = None
    models: list[ModelInfo]
    default_model: str


def _load_dynamic_models(provider_id: str, default_fallback: list[ModelInfo]) -> list[ModelInfo]:
    json_path = os.path.join(os.path.dirname(__file__), "data", "models-api.json")
    try:
        if os.path.exists(json_path):
            with open(json_path, encoding="utf-8") as f:
                data = json.load(f)
                provider_data = data.get(provider_id, {}).get("models", {})
                if provider_data:
                    oauth_models = {m.id for m in default_fallback if m.oauth_compatible}
                    models = []
                    for m_id, m_data in provider_data.items():
                        models.append(
                            ModelInfo(
                                id=m_id,
                                name=m_data.get("name", m_id),
                                context_window=m_data.get("limit", {}).get("context", 128000),
                                max_output_tokens=m_data.get("limit", {}).get("output", 4096),
                                supports_vision="image"
                                in m_data.get("modalities", {}).get("input", []),
                                reasoning_type="native"
                                if m_data.get("reasoning", False)
                                else "instruct",
                                oauth_compatible=(m_id in oauth_models),
                            )
                        )
                    return sorted(models, key=lambda x: x.id, reverse=True)
    except Exception:
        pass
    return default_fallback


class ModelRegistry:
    """
    Centralized registry for all AI models supported by PathRAG.
    """

    # instruct_type values from OpenRouter that indicate native reasoning
    NATIVE_INSTRUCT_TYPES: ClassVar[set[str]] = {"deepseek-r1", "qwq"}

    PROVIDERS: ClassVar[dict[str, ProviderInfo]] = {
        "openai": ProviderInfo(
            id="openai",
            name="OpenAI",
            default_model="gpt-4o",
            models=[
                ModelInfo(id="o3", name="o3", context_window=200000, reasoning_type="native"),
                ModelInfo(
                    id="o3-mini",
                    name="o3 Mini",
                    context_window=200000,
                    reasoning_type="native",
                ),
                ModelInfo(
                    id="o4-mini",
                    name="o4 Mini",
                    context_window=200000,
                    reasoning_type="native",
                ),
                ModelInfo(id="o1", name="o1", context_window=200000, reasoning_type="native"),
                ModelInfo(
                    id="o1-preview",
                    name="o1 Preview",
                    context_window=128000,
                    reasoning_type="native",
                ),
                ModelInfo(
                    id="o1-mini",
                    name="o1 Mini",
                    context_window=128000,
                    reasoning_type="native",
                ),
                ModelInfo(id="gpt-4.1", name="GPT-4.1", context_window=1047576),
                ModelInfo(id="gpt-4.1-mini", name="GPT-4.1 Mini", context_window=1047576),
                ModelInfo(id="gpt-4.1-nano", name="GPT-4.1 Nano", context_window=1047576),
                ModelInfo(
                    id="gpt-4o",
                    name="GPT-4o",
                    context_window=128000,
                    supports_vision=True,
                ),
                ModelInfo(
                    id="gpt-4o-mini",
                    name="GPT-4o Mini",
                    context_window=128000,
                    supports_vision=True,
                ),
                ModelInfo(
                    id="gpt-4-turbo",
                    name="GPT-4 Turbo",
                    context_window=128000,
                    supports_vision=True,
                ),
                ModelInfo(id="gpt-3.5-turbo", name="GPT-3.5 Turbo", context_window=16000),
            ],
        ),
        "gemini": ProviderInfo(
            id="gemini",
            name="Google Gemini",
            default_model="gemini-2.5-flash",
            models=_load_dynamic_models(
                "google",
                [
                    ModelInfo(
                        id="gemini-3.1-pro-preview",
                        name="Gemini 3.1 Pro Preview",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-3-pro-preview",
                        name="Gemini 3 Pro Preview",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-3-flash-preview",
                        name="Gemini 3 Flash Preview",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-2.5-flash",
                        name="Gemini 2.5 Flash",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-2.5-pro",
                        name="Gemini 2.5 Pro",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-2.0-flash",
                        name="Gemini 2.0 Flash",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=False,
                    ),
                    ModelInfo(
                        id="gemini-1.5-pro",
                        name="Gemini 1.5 Pro",
                        context_window=2000000,
                        supports_vision=True,
                        oauth_compatible=False,
                    ),
                    ModelInfo(
                        id="gemini-1.5-flash",
                        name="Gemini 1.5 Flash",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=False,
                    ),
                    ModelInfo(
                        id="gemini-1.0-pro",
                        name="Gemini 1.0 Pro",
                        context_window=32000,
                        oauth_compatible=False,
                    ),
                ],
            ),
        ),
        "deepseek": ProviderInfo(
            id="deepseek",
            name="DeepSeek",
            default_model="deepseek-chat",
            models=[
                ModelInfo(id="deepseek-chat", name="DeepSeek Chat (V3)", context_window=64000),
                ModelInfo(id="deepseek-coder", name="DeepSeek Coder", context_window=64000),
                ModelInfo(
                    id="deepseek-reasoner",
                    name="DeepSeek Reasoner (R1)",
                    context_window=64000,
                    reasoning_type="native",
                ),
            ],
        ),
        "deepinfra": ProviderInfo(
            id="deepinfra",
            name="DeepInfra",
            default_model="Qwen/Qwen3-32B",
            models=[
                # Qwen3 series - Thinking variants are native reasoning
                ModelInfo(
                    id="Qwen/Qwen3-Max",
                    name="Qwen3 Max",
                    context_window=32768,
                    reasoning_type="hybrid",
                ),
                ModelInfo(
                    id="Qwen/Qwen3-Max-Thinking",
                    name="Qwen3 Max Thinking",
                    context_window=32768,
                    reasoning_type="native",
                ),
                ModelInfo(
                    id="Qwen/Qwen3-235B-A22B-Instruct-2507",
                    name="Qwen3 235B-A22B Instruct",
                    context_window=32768,
                ),
                ModelInfo(
                    id="Qwen/Qwen3-235B-A22B-Thinking-2507",
                    name="Qwen3 235B-A22B Thinking",
                    context_window=32768,
                    reasoning_type="native",
                ),
                ModelInfo(
                    id="Qwen/Qwen3-Coder-480B-A35B-Instruct-Turbo",
                    name="Qwen3 Coder 480B Turbo",
                    context_window=32768,
                ),
                ModelInfo(
                    id="Qwen/Qwen3-Coder-480B-A35B-Instruct",
                    name="Qwen3 Coder 480B",
                    context_window=32768,
                ),
                ModelInfo(
                    id="Qwen/Qwen3-Next-80B-A3B-Instruct",
                    name="Qwen3 Next 80B",
                    context_window=32768,
                ),
                ModelInfo(
                    id="Qwen/Qwen3-32B",
                    name="Qwen3 32B",
                    context_window=32768,
                    reasoning_type="hybrid",
                ),
                ModelInfo(
                    id="Qwen/Qwen3-30B-A3B",
                    name="Qwen3 30B-A3B",
                    context_window=32768,
                    reasoning_type="hybrid",
                ),
                ModelInfo(
                    id="Qwen/Qwen3-14B",
                    name="Qwen3 14B",
                    context_window=32768,
                    reasoning_type="hybrid",
                ),
                # Qwen3 VL (vision)
                ModelInfo(
                    id="Qwen/Qwen3-VL-235B-A22B-Instruct",
                    name="Qwen3 VL 235B",
                    context_window=32768,
                    supports_vision=True,
                ),
                ModelInfo(
                    id="Qwen/Qwen3-VL-30B-A3B-Instruct",
                    name="Qwen3 VL 30B",
                    context_window=32768,
                    supports_vision=True,
                ),
                # Qwen2.5 series
                ModelInfo(
                    id="Qwen/Qwen2.5-72B-Instruct",
                    name="Qwen2.5 72B Instruct",
                    context_window=32768,
                ),
                ModelInfo(
                    id="Qwen/Qwen2.5-VL-32B-Instruct",
                    name="Qwen2.5 VL 32B",
                    context_window=32768,
                    supports_vision=True,
                ),
                # Llama / Mistral / Gemma
                ModelInfo(
                    id="meta-llama/Meta-Llama-3-70B-Instruct",
                    name="Llama 3 70B Instruct",
                ),
                ModelInfo(id="meta-llama/Meta-Llama-3-8B-Instruct", name="Llama 3 8B Instruct"),
                ModelInfo(id="meta-llama/Llama-2-70b-chat-hf", name="Llama 2 70B Chat"),
                ModelInfo(id="mistralai/Mixtral-8x7B-Instruct-v0.1", name="Mixtral 8x7B"),
                ModelInfo(id="mistralai/Mistral-7B-Instruct-v0.2", name="Mistral 7B"),
                ModelInfo(id="google/gemma-7b-it", name="Gemma 7B IT"),
            ],
        ),
        "openrouter": ProviderInfo(
            id="openrouter",
            name="OpenRouter",
            default_model="google/gemini-2.5-flash",
            models=[
                ModelInfo(
                    id="google/gemini-2.5-flash",
                    name="Gemini 2.5 Flash",
                    context_window=1000000,
                    supports_vision=True,
                    reasoning_type="hybrid",
                ),
                ModelInfo(
                    id="google/gemini-2.5-pro",
                    name="Gemini 2.5 Pro",
                    context_window=1000000,
                    supports_vision=True,
                    reasoning_type="hybrid",
                ),
                ModelInfo(
                    id="google/gemini-2.0-flash-001",
                    name="Gemini 2.0 Flash",
                    context_window=1000000,
                    supports_vision=True,
                ),
                ModelInfo(
                    id="anthropic/claude-3.5-sonnet",
                    name="Claude 3.5 Sonnet",
                    context_window=200000,
                ),
                ModelInfo(
                    id="anthropic/claude-3.5-haiku",
                    name="Claude 3.5 Haiku",
                    context_window=200000,
                ),
                ModelInfo(
                    id="anthropic/claude-3-opus",
                    name="Claude 3 Opus",
                    context_window=200000,
                ),
                ModelInfo(
                    id="anthropic/claude-3-haiku",
                    name="Claude 3 Haiku",
                    context_window=200000,
                ),
                ModelInfo(
                    id="meta-llama/llama-4-scout",
                    name="Llama 4 Scout",
                    context_window=10000000,
                    supports_vision=True,
                ),
                ModelInfo(
                    id="meta-llama/llama-3.1-405b-instruct",
                    name="Llama 3.1 405B",
                    context_window=128000,
                ),
                ModelInfo(
                    id="meta-llama/llama-3.1-70b-instruct",
                    name="Llama 3.1 70B",
                    context_window=128000,
                ),
                ModelInfo(
                    id="meta-llama/llama-3.1-8b-instruct",
                    name="Llama 3.1 8B",
                    context_window=128000,
                ),
                ModelInfo(
                    id="qwen/qwen3.5-397b-a17b",
                    name="Qwen 3.5 - 397B",
                    context_window=131072,
                    supports_vision=True,
                    reasoning_type="hybrid",
                ),
                ModelInfo(
                    id="mistralai/mistral-large-latest",
                    name="Mistral Large",
                    context_window=32000,
                ),
                ModelInfo(
                    id="deepseek/deepseek-chat-v3-0324",
                    name="DeepSeek V3 (0324)",
                    context_window=64000,
                ),
            ],
        ),
        "mimo": ProviderInfo(
            id="mimo",
            name="MiMo",
            default_model="mimo-v2-flash",
            models=[
                ModelInfo(id="mimo-v2-flash", name="MiMo v2 Flash"),
                ModelInfo(id="mimo-v2-pro", name="MiMo v2 Pro"),
            ],
        ),
        "mistral": ProviderInfo(
            id="mistral",
            name="Mistral AI",
            default_model="mistral-large-latest",
            models=[
                ModelInfo(id="mistral-large-latest", name="Mistral Large"),
                ModelInfo(id="pixtral-12b", name="Pixtral 12B", supports_vision=True),
                ModelInfo(id="ministral-3b-latest", name="Ministral 3B"),
            ],
        ),
        "cohere": ProviderInfo(
            id="cohere",
            name="Cohere",
            default_model="command-r-plus",
            models=[
                ModelInfo(id="command-r-plus", name="Command R+"),
                ModelInfo(id="command-r", name="Command R"),
            ],
        ),
        "xai": ProviderInfo(
            id="xai",
            name="xAI",
            default_model="grok-beta",
            models=[
                ModelInfo(id="grok-beta", name="Grok Beta"),
                ModelInfo(id="grok-2-latest", name="Grok 2"),
                ModelInfo(
                    id="grok-3-latest",
                    name="Grok 3 (Estimate)",
                    reasoning_type="native",
                ),
            ],
        ),
        "perplexity": ProviderInfo(
            id="perplexity",
            name="Perplexity AI",
            default_model="llama-3-sonar-large-32k-online",
            models=[
                ModelInfo(id="llama-3-sonar-large-32k-online", name="Sonar Large 32k Online"),
                ModelInfo(id="llama-3-sonar-small-32k-online", name="Sonar Small 32k Online"),
            ],
        ),
        "groq": ProviderInfo(
            id="groq",
            name="Groq",
            default_model="llama3-70b-8192",
            models=[
                ModelInfo(id="llama3-70b-8192", name="Llama 3 70B"),
                ModelInfo(id="mixtral-8x7b-32768", name="Mixtral 8x7B"),
                ModelInfo(id="llama3-8b-8192", name="Llama 3 8B"),
                ModelInfo(id="llama-3.3-70b-versatile", name="Llama 3.3 70B Versatile"),
            ],
        ),
        "sambanova": ProviderInfo(
            id="sambanova",
            name="SambaNova",
            default_model="Meta-Llama-3.1-405B-Instruct",
            models=[
                ModelInfo(id="Meta-Llama-3.1-405B-Instruct", name="Llama 3.1 405B"),
                ModelInfo(id="Meta-Llama-3.1-70B-Instruct", name="Llama 3.1 70B"),
                ModelInfo(id="Meta-Llama-3.1-8B-Instruct", name="Llama 3.1 8B"),
            ],
        ),
        "together": ProviderInfo(
            id="together",
            name="Together AI",
            default_model="meta-llama/Llama-3-70b-chat-hf",
            models=[
                ModelInfo(id="meta-llama/Llama-3-70b-chat-hf", name="Llama 3 70B"),
                ModelInfo(id="meta-llama/Llama-3-8b-chat-hf", name="Llama 3 8B"),
            ],
        ),
        "fireworks": ProviderInfo(
            id="fireworks",
            name="Fireworks AI",
            default_model="accounts/fireworks/models/llama-v3-70b-instruct",
            models=[
                ModelInfo(
                    id="accounts/fireworks/models/llama-v3-70b-instruct",
                    name="Llama 3 70B",
                ),
                ModelInfo(
                    id="accounts/fireworks/models/llama-v3-8b-instruct",
                    name="Llama 3 8B",
                ),
            ],
        ),
        "siliconflow": ProviderInfo(
            id="siliconflow",
            name="SiliconFlow",
            default_model="Qwen/Qwen2.5-72B-Instruct",
            models=[
                ModelInfo(id="Qwen/Qwen2.5-72B-Instruct", name="Qwen 2.5 72B"),
                ModelInfo(id="Qwen/Qwen2.5-7B-Instruct", name="Qwen 2.5 7B"),
            ],
        ),
        "huggingface": ProviderInfo(
            id="huggingface",
            name="Hugging Face",
            default_model="meta-llama/Meta-Llama-3-70B-Instruct",
            models=[
                ModelInfo(id="meta-llama/Meta-Llama-3-70B-Instruct", name="Llama 3 70B"),
            ],
        ),
        "aws": ProviderInfo(
            id="aws",
            name="AWS Bedrock",
            default_model="amazon.titan-text-express-v1",
            models=[
                ModelInfo(id="amazon.titan-text-express-v1", name="Titan Text Express"),
                ModelInfo(id="anthropic.claude-3-sonnet-20240229-v1:0", name="Claude 3 Sonnet"),
            ],
        ),
        "azure": ProviderInfo(
            id="azure",
            name="Azure AI Foundry",
            default_model="gpt-4o",
            models=[
                ModelInfo(id="gpt-4o", name="GPT-4o (Azure)"),
                ModelInfo(id="phi-4", name="Phi-4"),
            ],
        ),
        "ollama": ProviderInfo(
            id="ollama",
            name="Ollama (Localhost)",
            default_model="llama3",
            models=[
                ModelInfo(id="llama3", name="Llama 3"),
                ModelInfo(id="mistral", name="Mistral"),
                ModelInfo(id="qwen2.5", name="Qwen 2.5"),
            ],
        ),
        "custom": ProviderInfo(
            id="custom",
            name="Custom / Local",
            default_model="custom-model",
            models=[
                ModelInfo(id="custom-model", name="Custom Model (defined in settings)"),
            ],
        ),
        "openai_oauth": ProviderInfo(
            id="openai_oauth",
            name="OpenAI (OAuth)",
            default_model="gpt-4o",
            models=[
                ModelInfo(
                    id="o1-preview",
                    name="o1 Preview",
                    context_window=128000,
                    reasoning_type="native",
                ),
                ModelInfo(
                    id="o1-mini",
                    name="o1 Mini",
                    context_window=128000,
                    reasoning_type="native",
                ),
                ModelInfo(
                    id="gpt-4o",
                    name="GPT-4o",
                    context_window=128000,
                    supports_vision=True,
                ),
                ModelInfo(
                    id="gpt-4o-mini",
                    name="GPT-4o Mini",
                    context_window=128000,
                    supports_vision=True,
                ),
            ],
        ),
        "google_oauth": ProviderInfo(
            id="google_oauth",
            name="Google (OAuth)",
            default_model="gemini-2.5-flash",
            models=_load_dynamic_models(
                "google",
                [
                    ModelInfo(
                        id="gemini-3.1-pro-preview",
                        name="Gemini 3.1 Pro Preview",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-3-pro-preview",
                        name="Gemini 3 Pro Preview",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-3-flash-preview",
                        name="Gemini 3 Flash Preview",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-2.5-flash",
                        name="Gemini 2.5 Flash",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-2.5-pro",
                        name="Gemini 2.5 Pro",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=True,
                    ),
                    ModelInfo(
                        id="gemini-2.0-flash",
                        name="Gemini 2.0 Flash",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=False,
                    ),
                    ModelInfo(
                        id="gemini-1.5-pro",
                        name="Gemini 1.5 Pro",
                        context_window=2000000,
                        supports_vision=True,
                        oauth_compatible=False,
                    ),
                    ModelInfo(
                        id="gemini-1.5-flash",
                        name="Gemini 1.5 Flash",
                        context_window=1000000,
                        supports_vision=True,
                        oauth_compatible=False,
                    ),
                ],
            ),
        ),
    }

    EMBEDDING_PROVIDERS: ClassVar[dict[str, ProviderInfo]] = {
        "openai": ProviderInfo(
            id="openai",
            name="OpenAI",
            default_model="text-embedding-3-small",
            models=[
                ModelInfo(id="text-embedding-3-small", name="Text Embedding 3 Small"),
                ModelInfo(id="text-embedding-3-large", name="Text Embedding 3 Large"),
                ModelInfo(id="text-embedding-ada-002", name="Text Embedding Ada 002"),
            ],
        ),
        "gemini": ProviderInfo(
            id="gemini",
            name="Google Gemini",
            default_model="text-embedding-004",
            models=[
                ModelInfo(id="text-embedding-004", name="Text Embedding 004"),
                ModelInfo(id="embedding-001", name="Embedding 001"),
            ],
        ),
        "deepinfra": ProviderInfo(
            id="deepinfra",
            name="DeepInfra",
            default_model="sentence-transformers/all-MiniLM-L6-v2",
            models=[
                ModelInfo(id="sentence-transformers/all-MiniLM-L6-v2", name="all-MiniLM-L6-v2"),
                ModelInfo(id="Qwen/Qwen3-Embedding-4B", name="Qwen3 Embedding 4B"),
                ModelInfo(id="Qwen/Qwen3-Embedding-8B", name="Qwen3 Embedding 8B"),
            ],
        ),
        "jina": ProviderInfo(
            id="jina",
            name="Jina AI",
            default_model="jina-embeddings-v3",
            models=[
                ModelInfo(id="jina-embeddings-v3", name="Jina Embeddings v3"),
                ModelInfo(id="jina-embeddings-v2-base-en", name="Jina Embeddings v2 Base EN"),
                ModelInfo(id="jina-embeddings-v2-base-pt", name="Jina Embeddings v2 Base PT"),
            ],
        ),
    }

    STT_PROVIDERS: ClassVar[dict[str, ProviderInfo]] = {
        "openai": ProviderInfo(
            id="openai",
            name="OpenAI",
            default_model="whisper-1",
            models=[
                ModelInfo(id="whisper-1", name="Whisper 1 (OpenAI)"),
            ],
        ),
        "groq": ProviderInfo(
            id="groq",
            name="Groq",
            default_model="whisper-large-v3",
            models=[
                ModelInfo(id="whisper-large-v3", name="Whisper Large V3"),
                ModelInfo(id="whisper-large-v3-turbo", name="Whisper Large V3 Turbo"),
                ModelInfo(id="distil-whisper-large-v3-en", name="Distil Whisper Large V3 (EN)"),
            ],
        ),
    }

    @classmethod
    def classify_reasoning(
        cls,
        model_id: str,
        provider: str = "",
        supported_parameters: list | None = None,
        instruct_type: str | None = None,
    ) -> str:
        """Classify a model's reasoning type.

        Returns:
            "instruct" - never thinks (GPT-4o-mini, Llama, etc.)
            "native"   - always thinks (o3, R1, QwQ)
            "hybrid"   - thinks only if asked (Gemma 4, Qwen 3.5)

        Priority:
            1. OpenRouter API metadata (supported_parameters + instruct_type)
            2. Static registry lookup
            3. Name-based heuristic fallback
        """
        # 1. If we have OpenRouter API metadata, use precise classification
        if supported_parameters is not None:
            has_reasoning = "reasoning" in supported_parameters
            if not has_reasoning:
                return "instruct"
            if instruct_type and instruct_type in cls.NATIVE_INSTRUCT_TYPES:
                return "native"
            return "hybrid"

        # 2. Static registry lookup
        mdl_lower = model_id.lower()
        for prov in cls.PROVIDERS.values():
            for m in prov.models:
                if m.id.lower() == mdl_lower:
                    return m.reasoning_type

        # 3. LiteLLM community database fallback
        try:
            from pathyderm.llm.litellm_data import litellm_lookup

            _litellm_info = litellm_lookup(provider, model_id)
            if _litellm_info:
                if _litellm_info.supports_reasoning:
                    # LiteLLM marks models with supports_reasoning=True
                    # but doesn't distinguish native vs hybrid. Use name heuristics:
                    if any(
                        x in mdl_lower
                        for x in [
                            "-r1",
                            "/qwq",
                            "-reasoner",
                            "thinking",
                            "-think",
                            "distill",
                        ]
                    ):
                        return "native"
                    if mdl_lower.startswith("o") and any(
                        x in mdl_lower for x in ["o1", "o3", "o4"]
                    ):
                        return "native"
                    return "hybrid"
                else:
                    return "instruct"
        except Exception:
            pass  # LiteLLM unavailable — fall through to heuristics

        # 4. Name-based heuristic for unregistered models (last resort)
        if any(x in mdl_lower for x in ["-r1", "/qwq", "-reasoner"]) and "distill" not in mdl_lower:
            return "native"
        if mdl_lower.startswith("o") and any(x in mdl_lower for x in ["o1", "o3", "o4"]):
            return "native"
        if "thinking" in mdl_lower or "-think" in mdl_lower:
            return "native"
        if "distill" in mdl_lower:
            return "native"  # distilled models still always think
        if any(x in mdl_lower for x in ["plus", "gemma-4", "qwen3.5", "qwen3.6"]):
            return "hybrid"

        return "instruct"

    @classmethod
    def get_providers(cls) -> list[ProviderInfo]:
        return list(cls.PROVIDERS.values())

    @classmethod
    def get_models_by_provider(cls, provider_id: str) -> list[ModelInfo]:
        provider = cls.PROVIDERS.get(provider_id)
        if provider:
            return provider.models
        return []

    @classmethod
    def get_embedding_providers(cls) -> list[ProviderInfo]:
        return list(cls.EMBEDDING_PROVIDERS.values())

    @classmethod
    def get_embedding_models_by_provider(cls, provider_id: str) -> list[ModelInfo]:
        provider = cls.EMBEDDING_PROVIDERS.get(provider_id)
        if provider:
            return provider.models
        return []

    @classmethod
    def get_stt_providers(cls) -> list[ProviderInfo]:
        return list(cls.STT_PROVIDERS.values())

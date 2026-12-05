from datetime import datetime
from typing import Union

from pydantic import BaseModel


class EntityType(BaseModel):
    name: str
    description: str | None = None


class UserProfile(BaseModel):
    id: int
    username: str
    email: str
    created_at: datetime
    theme: str | None = None

    class Config:
        from_attributes = True


class UserList(BaseModel):
    users: list[UserProfile]

    class Config:
        from_attributes = True


class ThemeUpdate(BaseModel):
    theme: str


class APISettings(BaseModel):
    provider: str | None = None  # 'openai', 'deepseek', 'gemini', etc.
    embedding_provider: str | None = None  # 'openai', 'deepseek', 'gemini'
    openai_api_key: str | None = None
    deepinfra_api_key: str | None = None
    extraction_engine: str | None = "docling"
    olmocr_safety_enabled: bool | None = True
    olmocr_max_pages: int | None = 10

    # Custom Entity Types
    entity_types: list[Union[str, "EntityType"]] | None = None
    extraction_instructions: str | None = None
    exclude_headers_footers: bool | None = False

    # AI Deduplication
    dedup_llm_enabled: bool | None = False
    dedup_llm_model: str | None = None

    deepseek_api_key: str | None = None
    gemini_api_key: str | None = None
    openrouter_api_key: str | None = None
    custom_api_key: str | None = None
    custom_api_base_url: str | None = None
    custom_api_model: str | None = None
    jina_api_key: str | None = None
    mimo_api_key: str | None = None
    mimo_model: str | None = None
    moonshot_api_key: str | None = None
    anthropic_api_key: str | None = None
    zai_api_key: str | None = None
    mistral_api_key: str | None = None
    cohere_api_key: str | None = None
    xai_api_key: str | None = None
    perplexity_api_key: str | None = None
    groq_api_key: str | None = None
    sambanova_api_key: str | None = None
    together_api_key: str | None = None
    fireworks_api_key: str | None = None
    siliconflow_api_key: str | None = None
    huggingface_api_key: str | None = None
    aws_access_key: str | None = None
    aws_secret_key: str | None = None
    aws_region: str | None = None
    azure_api_key: str | None = None
    azure_endpoint: str | None = None
    ollama_base_url: str | None = None
    model: str | None = None
    embedding_model: str | None = None
    stt_model: str | None = None
    chunk_token_size: int | None = 600
    chunk_overlap_token_size: int | None = 80
    chunk_min_token_size: int | None = 100
    max_token_for_text_unit: int | None = 4000
    max_concurrent_docs: int | None = 5
    concurrent_requests: int | None = 16
    concurrent_requests_llm: int | None = 8
    concurrent_requests_embedding: int | None = 24
    concurrent_requests_rerank: int | None = 4
    app_script_webhook_url: str | None = None
    google_docs_folder_id: str | None = None
    advanced_config: dict | None = None

    # Chat Defaults
    default_chat_model: str | None = "default"
    secondary_chat_model: str | None = None
    default_chat_tokens: int | None = 4000
    default_chat_chunks: int | None = 20
    allowed_models: list[str] | None = None

    # Prompt Defaults
    default_prompt_model: str | None = "default"
    secondary_prompt_model: str | None = None
    default_prompt_chunks: int | None = 20

    # Keyword Extraction Model
    keyword_extraction_model: str | None = None  # e.g. 'openai:gpt-4o-mini'

    # Worker Agent Model (Sub-Iterative Agent)
    worker_agent_model: str | None = None

    # Agent Max Iterations: 0 = auto (model decides), >0 = fixed limit
    agent_max_iterations: int | None = 0

    # Test LLM Model (Professora)
    test_llm_model: str | None = None

    # Agent Domain Guidance — domain instructions injected into the agent’s system prompt
    # Use it to teach the agent how to distinguish concepts that look the same but are different in their domain.
    # Organizational example: "RESPONSIBLE . . LOCAL OF EXECUTION. They are distinct entities."
    # Medical example: "DIAGNOSTIC (disease)
    # Financial example: "Gross revenue differs from net revenue. Deductions and taxes change the total."
    # Format: free text. It will be injected as section "# Domain Guide" into the agent's system prompt.
    agent_domain_guidance: str | None = None

    # Reasoning toggles per role
    enable_reasoning_main: bool | None = False
    enable_reasoning_worker: bool | None = False
    enable_reasoning_keyword: bool | None = False
    show_reasoning_main: bool | None = True


class APISettingsResponse(BaseModel):
    provider: str | None = None
    embedding_provider: str | None = None
    model: str | None = None
    embedding_model: str | None = None
    stt_model: str | None = None
    chunk_token_size: int | None = None
    chunk_overlap_token_size: int | None = None
    chunk_min_token_size: int | None = None
    max_token_for_text_unit: int | None = None
    max_concurrent_docs: int | None = None
    concurrent_requests: int | None = None
    concurrent_requests_llm: int | None = None
    concurrent_requests_embedding: int | None = None
    concurrent_requests_rerank: int | None = None
    has_openai_key: bool = False
    has_deepinfra_key: bool = False
    extraction_engine: str | None = "docling"
    olmocr_safety_enabled: bool | None = True
    olmocr_max_pages: int | None = 10
    entity_types: list[str | EntityType] | None = None
    extraction_instructions: str | None = None
    exclude_headers_footers: bool | None = False
    dedup_llm_enabled: bool | None = False
    dedup_llm_model: str | None = None
    has_deepseek_key: bool = False
    has_gemini_key: bool = False
    has_openrouter_key: bool = False
    has_custom_key: bool = False
    custom_api_base_url: str | None = None
    custom_api_model: str | None = None
    has_jina_key: bool = False
    has_mimo_key: bool = False
    mimo_model: str | None = None
    has_moonshot_key: bool = False
    has_anthropic_key: bool = False
    has_zai_key: bool = False
    has_mistral_key: bool = False
    has_cohere_key: bool = False
    has_xai_key: bool = False
    has_perplexity_key: bool = False
    has_groq_key: bool = False
    has_sambanova_key: bool = False
    has_together_key: bool = False
    has_fireworks_key: bool = False
    has_siliconflow_key: bool = False
    has_huggingface_key: bool = False
    has_aws_key: bool = False
    has_azure_key: bool = False
    has_ollama_base_url: bool = False
    app_script_webhook_url: str | None = None
    google_docs_folder_id: str | None = None
    advanced_config: dict | None = None

    # Google OAuth (Drive) status
    google_oauth_connected: bool = False
    google_oauth_email: str | None = None

    # Google Gemini CLI OAuth status
    gemini_oauth_connected: bool = False
    gemini_oauth_email: str | None = None

    # OpenAI OAuth status
    openai_oauth_connected: bool = False
    openai_oauth_account: str | None = None

    # Chat Defaults
    default_chat_model: str | None = "default"
    secondary_chat_model: str | None = None
    default_chat_tokens: int | None = 4000
    default_chat_chunks: int | None = 20
    allowed_models: list[str] | None = None

    # Prompt Defaults
    default_prompt_model: str | None = "default"
    secondary_prompt_model: str | None = None
    default_prompt_chunks: int | None = 20

    # Keyword Extraction Model
    keyword_extraction_model: str | None = None

    # Worker Agent Model (Sub-Iterative Agent)
    worker_agent_model: str | None = None

    # Agent Max Iterations
    agent_max_iterations: int | None = 0

    # Test LLM Model (Professora)
    test_llm_model: str | None = None

    # Agent Domain Guidance
    agent_domain_guidance: str | None = None

    # Reasoning toggles per role
    enable_reasoning_main: bool | None = False
    enable_reasoning_worker: bool | None = False
    enable_reasoning_keyword: bool | None = False
    show_reasoning_main: bool | None = True

    class Config:
        from_attributes = True


class APITestRequest(BaseModel):
    provider: str
    openai_api_key: str | None = None
    deepinfra_api_key: str | None = None
    deepseek_api_key: str | None = None
    gemini_api_key: str | None = None
    openrouter_api_key: str | None = None
    custom_api_key: str | None = None
    custom_api_base_url: str | None = None
    custom_api_model: str | None = None
    jina_api_key: str | None = None
    mimo_api_key: str | None = None
    mimo_model: str | None = None
    moonshot_api_key: str | None = None
    anthropic_api_key: str | None = None
    zai_api_key: str | None = None
    mistral_api_key: str | None = None
    cohere_api_key: str | None = None
    xai_api_key: str | None = None
    perplexity_api_key: str | None = None
    groq_api_key: str | None = None
    sambanova_api_key: str | None = None
    together_api_key: str | None = None
    fireworks_api_key: str | None = None
    siliconflow_api_key: str | None = None
    huggingface_api_key: str | None = None
    aws_access_key: str | None = None
    aws_secret_key: str | None = None
    aws_region: str | None = None
    azure_api_key: str | None = None
    azure_endpoint: str | None = None
    ollama_base_url: str | None = None
    model: str | None = None


class APITestResponse(BaseModel):
    success: bool
    message: str
    details: str | None = None


from pydantic import BaseModel


class SystemPromptUpdate(BaseModel):
    content: str

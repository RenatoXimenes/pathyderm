import json
import logging

import aiohttp
from fastapi import APIRouter, Depends, HTTPException

# Use the new SDK as per requirements.txt
from google import genai
from openai import AsyncOpenAI
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.db.orm import SystemPrompt, User, UserSettings, get_db
from pathyderm.lib.prompts import PROMPTS
from pathyderm.llm.model_registry import ModelRegistry

from .schemas import (
    APISettings,
    APISettingsResponse,
    APITestRequest,
    APITestResponse,
    EntityType,
    ThemeUpdate,
    UserList,
    UserProfile,
)

router = APIRouter(prefix="/users", tags=["Users"], dependencies=[Depends(get_current_active_user)])

logger = logging.getLogger(__name__)


MASKED_SECRET = "••••••••"


def _mask_custom_profile_keys(advanced_config: dict | None) -> dict | None:
    if not isinstance(advanced_config, dict):
        return advanced_config
    out = dict(advanced_config)
    profiles = out.get("custom_model_profiles")
    if isinstance(profiles, list):
        masked_profiles = []
        for profile in profiles:
            if not isinstance(profile, dict):
                masked_profiles.append(profile)
                continue
            p = dict(profile)
            if p.get("api_key"):
                p["api_key"] = MASKED_SECRET
            masked_profiles.append(p)
        out["custom_model_profiles"] = masked_profiles
    return out


def _merge_custom_profile_keys(new_config: dict | None, old_config: dict | None) -> dict | None:
    if not isinstance(new_config, dict):
        return new_config
    # Real merge: starts with old_config as a basis for preserving keys
    # which the frontend does not know (e.g. chunk_min_token_size injected
    # programmatically, or flags set by other endpoints).
    out = dict(old_config) if isinstance(old_config, dict) else {}
    out.update(new_config)

    profiles = out.get("custom_model_profiles")
    if not isinstance(profiles, list):
        return out

    old_profiles = {}
    if isinstance(old_config, dict) and isinstance(old_config.get("custom_model_profiles"), list):
        old_profiles = {
            p.get("id"): p
            for p in old_config.get("custom_model_profiles", [])
            if isinstance(p, dict) and p.get("id")
        }

    merged_profiles = []
    for profile in profiles:
        if not isinstance(profile, dict):
            merged_profiles.append(profile)
            continue
        p = dict(profile)
        if p.get("api_key") == MASKED_SECRET:
            old_key = (old_profiles.get(p.get("id")) or {}).get("api_key")
            if old_key:
                p["api_key"] = old_key
            else:
                p.pop("api_key", None)
        merged_profiles.append(p)
    out["custom_model_profiles"] = merged_profiles
    return out


@router.get("/", response_model=UserList)
async def get_users(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    if current_user.is_admin:
        users = db.query(User).all()
    else:
        users = db.query(User).filter(User.id == current_user.id).all()
    return {"users": users}


@router.get("/{user_id}", response_model=UserProfile)
async def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if not current_user.is_admin and current_user.id != user_id:
        raise HTTPException(status_code=403, detail="Not authorized")

    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("/theme", response_model=UserProfile)
async def update_theme(
    theme_data: ThemeUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Update the user's theme preference"""
    # Validate theme
    allowed_themes = ["blue", "red", "violet"]
    if theme_data.theme not in allowed_themes:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid theme. Allowed themes: {', '.join(allowed_themes)}",
        )

    # Update user theme
    user = db.query(User).filter(User.id == current_user.id).first()
    user.theme = theme_data.theme
    db.commit()
    db.refresh(user)

    return user


@router.get("/settings/api", response_model=APISettingsResponse)
async def get_api_settings(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    """Get the current user's API settings"""
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()

    if not settings:
        return APISettingsResponse()

    # Backward-compat: old provider "agent_runtime" was removed (was backend
    # external disabled). Standardizes for "openai" in GET so UI does not break
    # with existing providers saved in DB. Update endpoint rejects value.
    _legacy_providers = {"agent_runtime"}
    _provider = "openai" if settings.provider in _legacy_providers else settings.provider
    _embedding_provider = (
        "openai"
        if settings.embedding_provider in _legacy_providers
        else settings.embedding_provider
    )

    # chunk_min_token_size read from advanced_config (without dedicated column).
    _adv_for_read = settings.advanced_config or {}
    _chunk_min_value = _adv_for_read.get("chunk_min_token_size")
    response = APISettingsResponse(
        provider=_provider,
        embedding_provider=_embedding_provider,
        model=settings.model,
        embedding_model=settings.embedding_model,
        stt_model=settings.stt_model,
        chunk_token_size=settings.chunk_token_size,
        chunk_overlap_token_size=settings.chunk_overlap_token_size,
        chunk_min_token_size=int(_chunk_min_value) if _chunk_min_value is not None else None,
        max_token_for_text_unit=settings.max_token_for_text_unit,
        max_concurrent_docs=settings.max_concurrent_docs,
        concurrent_requests=settings.concurrent_requests,
        concurrent_requests_llm=settings.concurrent_requests_llm,
        concurrent_requests_embedding=settings.concurrent_requests_embedding,
        concurrent_requests_rerank=getattr(settings, "concurrent_requests_rerank", None),
        has_openai_key=bool(settings.openai_api_key),
        has_deepinfra_key=bool(settings.deepinfra_api_key),
        extraction_engine=settings.extraction_engine or "docling",
        # entity_types handled below
        extraction_instructions=settings.extraction_instructions,
        dedup_llm_enabled=settings.dedup_llm_enabled,
        dedup_llm_model=settings.dedup_llm_model,
        has_deepseek_key=bool(settings.deepseek_api_key),
        has_gemini_key=bool(settings.gemini_api_key),
        has_openrouter_key=bool(settings.openrouter_api_key),
        has_custom_key=bool(settings.custom_api_key),
        custom_api_base_url=settings.custom_api_base_url,
        custom_api_model=settings.custom_api_model,
        has_mimo_key=bool(settings.mimo_api_key),
        mimo_model=settings.mimo_model,
        has_moonshot_key=bool(settings.moonshot_api_key),
        has_anthropic_key=bool(settings.anthropic_api_key),
        has_zai_key=bool(settings.zai_api_key),
        has_jina_key=bool(settings.jina_api_key),
        has_mistral_key=bool(settings.mistral_api_key),
        has_cohere_key=bool(settings.cohere_api_key),
        has_xai_key=bool(settings.xai_api_key),
        has_perplexity_key=bool(settings.perplexity_api_key),
        has_groq_key=bool(settings.groq_api_key),
        has_sambanova_key=bool(settings.sambanova_api_key),
        has_together_key=bool(settings.together_api_key),
        has_fireworks_key=bool(settings.fireworks_api_key),
        has_siliconflow_key=bool(settings.siliconflow_api_key),
        has_huggingface_key=bool(settings.huggingface_api_key),
        has_aws_key=bool(settings.aws_access_key),
        has_azure_key=bool(settings.azure_api_key),
        has_ollama_base_url=bool(settings.ollama_base_url),
        app_script_webhook_url=settings.app_script_webhook_url,
        google_docs_folder_id=settings.google_docs_folder_id,
        advanced_config=_mask_custom_profile_keys(settings.advanced_config),
        google_oauth_connected=bool(settings.google_access_token),
        google_oauth_email=current_user.email if settings.google_access_token else None,
        gemini_oauth_connected=bool(settings.gemini_oauth_token),
        gemini_oauth_email=current_user.email if settings.gemini_oauth_token else None,
        openai_oauth_connected=bool(settings.openai_access_token),
        openai_oauth_account=settings.openai_account_id,
        default_chat_model=settings.default_chat_model,
        secondary_chat_model=settings.secondary_chat_model,
        default_chat_tokens=settings.default_chat_tokens,
        default_chat_chunks=settings.default_chat_chunks,
        default_prompt_model=settings.default_prompt_model,
        secondary_prompt_model=settings.secondary_prompt_model,
        default_prompt_chunks=settings.default_prompt_chunks,
        keyword_extraction_model=settings.keyword_extraction_model,
        worker_agent_model=settings.worker_agent_model,
        test_llm_model=settings.test_llm_model,
        agent_max_iterations=getattr(settings, "agent_max_iterations", 0) or 0,
        enable_reasoning_main=getattr(settings, "enable_reasoning_main", False) or False,
        enable_reasoning_worker=getattr(settings, "enable_reasoning_worker", False) or False,
        enable_reasoning_keyword=getattr(settings, "enable_reasoning_keyword", False) or False,
        show_reasoning_main=getattr(settings, "show_reasoning_main", True),
    )

    # Handle allowed_models parsing
    if settings.allowed_models:
        try:
            response.allowed_models = json.loads(settings.allowed_models)
        except json.JSONDecodeError:
            response.allowed_models = []

    # Handle entity_types parsing (JSON vs CSV vs Default)
    if settings.entity_types:
        try:
            # Try parsing as JSON (new format)
            parsed_types = json.loads(settings.entity_types)

            # Enrich/Fix even if valid JSON (to handle renaming)
            enriched_types = []
            default_map = {
                d["name"].lower(): d["description"] for d in PROMPTS["DEFAULT_ENTITY_TYPES"]
            }

            for item in parsed_types:
                # Handle string items (legacy mixed in JSON)
                if isinstance(item, str):
                    et_name = item
                    et_desc = None
                else:
                    et_name = item.get("name", "")
                    et_desc = item.get("description")

                et_lower = et_name.strip().lower()

                # If it's a string, try to enrich
                if isinstance(item, str):
                    desc = default_map.get(et_lower)
                    if desc:
                        enriched_types.append(EntityType(name=et_name, description=desc))
                    else:
                        enriched_types.append(et_name)
                else:
                    # Keep existing object but ensure it's a dict or EntityType
                    if isinstance(item, dict):
                        enriched_types.append(EntityType(**item))
                    else:
                        enriched_types.append(item)

            response.entity_types = enriched_types

        except json.JSONDecodeError:
            # Fallback to CSV (old format) - try to enrich with default descriptions
            raw_types = settings.entity_types.split(",")
            enriched_types = []

            # Create a lookup for default descriptions
            default_map = {
                d["name"].lower(): d["description"] for d in PROMPTS["DEFAULT_ENTITY_TYPES"]
            }

            for et_name in raw_types:
                et_name_clean = et_name.strip()
                et_lower = et_name_clean.lower()

                desc = default_map.get(et_lower)
                if desc:
                    enriched_types.append({"name": et_name_clean, "description": desc})
                else:
                    enriched_types.append(et_name_clean)

            response.entity_types = enriched_types
    else:
        # Use defaults from code if nothing saved
        # PROMPTS["DEFAULT_ENTITY_TYPES"] is a list of dicts: {"name": "...", "description": "..."}
        response.entity_types = [
            EntityType(**et) if isinstance(et, dict) else et
            for et in PROMPTS["DEFAULT_ENTITY_TYPES"]
        ]

    return response


@router.post("/settings/api", response_model=APISettingsResponse)
async def update_api_settings(
    settings_data: APISettings,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Update the user's API settings"""
    # Validate provider
    allowed_providers = [
        "openai",
        "deepseek",
        "gemini",
        "openrouter",
        "custom",
        "mimo",
        "deepinfra",
        "moonshot",
        "anthropic",
        "jina",
        "mistral",
        "cohere",
        "xai",
        "perplexity",
        "groq",
        "sambanova",
        "together",
        "fireworks",
        "siliconflow",
        "huggingface",
        "aws",
        "azure",
        "ollama",
    ]
    # Validate provider is set and valid
    provider_value = settings_data.provider
    if not provider_value:
        raise HTTPException(
            status_code=400,
            detail="Provider is required. Choose one from: openai, deepseek, gemini, openrouter, custom, deepinfra, mimo, moonshot, anthropic, jina",
        )
    if provider_value not in allowed_providers:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid provider. Allowed providers: {', '.join(allowed_providers)}",
        )
    settings_data.provider = provider_value

    if (
        settings_data.embedding_provider
        and settings_data.embedding_provider not in allowed_providers
    ):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid embedding provider. Allowed providers: {', '.join(allowed_providers)}",
        )

    # Get or create settings
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()

    if not settings:
        settings = UserSettings(user_id=current_user.id)
        db.add(settings)

    # Update settings
    settings.provider = settings_data.provider
    settings.model = settings_data.model
    if settings_data.embedding_provider:
        settings.embedding_provider = settings_data.embedding_provider
    if settings_data.embedding_model:
        settings.embedding_model = settings_data.embedding_model
    settings.stt_model = settings_data.stt_model
    settings.chunk_token_size = settings_data.chunk_token_size
    settings.chunk_overlap_token_size = settings_data.chunk_overlap_token_size
    # chunk_min_token_size: persisted in advanced_config (no dedicated column).
    # Read back on rag_manager via advanced_config.chunk_min_token_size.
    if settings_data.chunk_min_token_size is not None:
        if settings_data.advanced_config is None:
            settings_data.advanced_config = {}
        settings_data.advanced_config["chunk_min_token_size"] = int(
            settings_data.chunk_min_token_size
        )
    settings.max_token_for_text_unit = settings_data.max_token_for_text_unit
    if settings_data.max_concurrent_docs is not None:
        settings.max_concurrent_docs = settings_data.max_concurrent_docs
    settings.concurrent_requests = settings_data.concurrent_requests
    if settings_data.concurrent_requests_llm is not None:
        settings.concurrent_requests_llm = settings_data.concurrent_requests_llm
    if settings_data.concurrent_requests_embedding is not None:
        settings.concurrent_requests_embedding = settings_data.concurrent_requests_embedding
    if settings_data.concurrent_requests_rerank is not None:
        settings.concurrent_requests_rerank = settings_data.concurrent_requests_rerank
    settings.extraction_engine = settings_data.extraction_engine
    settings.olmocr_safety_enabled = settings_data.olmocr_safety_enabled
    settings.olmocr_max_pages = settings_data.olmocr_max_pages
    settings.dedup_llm_enabled = settings_data.dedup_llm_enabled
    settings.dedup_llm_model = settings_data.dedup_llm_model

    # Serialize allowed_models to JSON
    if settings_data.allowed_models is not None:
        settings.allowed_models = json.dumps(settings_data.allowed_models)
    else:
        settings.allowed_models = None

    # Serialize entity_types to JSON
    if settings_data.entity_types:
        serialized_types = []
        for et in settings_data.entity_types:
            if isinstance(et, str):
                serialized_types.append(et)
            else:
                # Assuming it's an EntityType Pydantic model
                serialized_types.append(et.model_dump())
        settings.entity_types = json.dumps(serialized_types)
    else:
        settings.entity_types = None
    settings.extraction_instructions = settings_data.extraction_instructions
    settings.exclude_headers_footers = settings_data.exclude_headers_footers
    settings.custom_api_base_url = settings_data.custom_api_base_url
    settings.custom_api_model = settings_data.custom_api_model
    if settings_data.advanced_config is not None:
        settings.advanced_config = _merge_custom_profile_keys(
            settings_data.advanced_config, settings.advanced_config
        )
    settings.mimo_model = settings_data.mimo_model
    settings.app_script_webhook_url = settings_data.app_script_webhook_url
    settings.google_docs_folder_id = settings_data.google_docs_folder_id
    # Update API keys (only if provided)
    if settings_data.openai_api_key:
        settings.openai_api_key = settings_data.openai_api_key
    if settings_data.deepinfra_api_key:
        settings.deepinfra_api_key = settings_data.deepinfra_api_key
    if settings_data.deepseek_api_key:
        settings.deepseek_api_key = settings_data.deepseek_api_key
    if settings_data.gemini_api_key:
        settings.gemini_api_key = settings_data.gemini_api_key
    if settings_data.openrouter_api_key:
        settings.openrouter_api_key = settings_data.openrouter_api_key
    if settings_data.custom_api_key:
        settings.custom_api_key = settings_data.custom_api_key
    if settings_data.custom_api_base_url:
        settings.custom_api_base_url = settings_data.custom_api_base_url
    if settings_data.custom_api_model:
        settings.custom_api_model = settings_data.custom_api_model

    if settings_data.mimo_api_key:
        # Sanitize key: strip whitespace and ensure ascii
        mimo_key = settings_data.mimo_api_key.strip()
        if not mimo_key.isascii():
            mimo_key = mimo_key.encode("ascii", "ignore").decode("ascii")
        settings.mimo_api_key = mimo_key
    if settings_data.mimo_model:
        settings.mimo_model = settings_data.mimo_model
    if settings_data.moonshot_api_key:
        settings.moonshot_api_key = settings_data.moonshot_api_key
    if settings_data.anthropic_api_key:
        settings.anthropic_api_key = settings_data.anthropic_api_key
    if settings_data.zai_api_key:
        settings.zai_api_key = settings_data.zai_api_key
    if settings_data.jina_api_key:
        settings.jina_api_key = settings_data.jina_api_key
    if settings_data.mistral_api_key:
        settings.mistral_api_key = settings_data.mistral_api_key
    if settings_data.cohere_api_key:
        settings.cohere_api_key = settings_data.cohere_api_key
    if settings_data.xai_api_key:
        settings.xai_api_key = settings_data.xai_api_key
    if settings_data.perplexity_api_key:
        settings.perplexity_api_key = settings_data.perplexity_api_key
    if settings_data.groq_api_key:
        settings.groq_api_key = settings_data.groq_api_key
    if settings_data.sambanova_api_key:
        settings.sambanova_api_key = settings_data.sambanova_api_key
    if settings_data.together_api_key:
        settings.together_api_key = settings_data.together_api_key
    if settings_data.fireworks_api_key:
        settings.fireworks_api_key = settings_data.fireworks_api_key
    if settings_data.siliconflow_api_key:
        settings.siliconflow_api_key = settings_data.siliconflow_api_key
    if settings_data.huggingface_api_key:
        settings.huggingface_api_key = settings_data.huggingface_api_key
    if settings_data.aws_access_key:
        settings.aws_access_key = settings_data.aws_access_key
    if settings_data.aws_secret_key:
        settings.aws_secret_key = settings_data.aws_secret_key
    if settings_data.aws_region:
        settings.aws_region = settings_data.aws_region
    if settings_data.azure_api_key:
        settings.azure_api_key = settings_data.azure_api_key
    if settings_data.azure_endpoint:
        settings.azure_endpoint = settings_data.azure_endpoint
    if settings_data.ollama_base_url:
        settings.ollama_base_url = settings_data.ollama_base_url
    if settings_data.app_script_webhook_url is not None:
        settings.app_script_webhook_url = settings_data.app_script_webhook_url

    # Save Chat Defaults
    settings.default_chat_model = settings_data.default_chat_model
    settings.secondary_chat_model = settings_data.secondary_chat_model
    settings.default_chat_tokens = settings_data.default_chat_tokens
    settings.default_chat_chunks = settings_data.default_chat_chunks

    # Save Prompt Defaults
    settings.default_prompt_model = settings_data.default_prompt_model
    settings.secondary_prompt_model = settings_data.secondary_prompt_model
    settings.default_prompt_chunks = settings_data.default_prompt_chunks

    # Save Keyword Extraction Model
    settings.keyword_extraction_model = settings_data.keyword_extraction_model
    settings.worker_agent_model = settings_data.worker_agent_model
    settings.test_llm_model = settings_data.test_llm_model
    settings.agent_max_iterations = settings_data.agent_max_iterations
    settings.enable_reasoning_main = settings_data.enable_reasoning_main or False
    settings.enable_reasoning_worker = settings_data.enable_reasoning_worker or False
    settings.enable_reasoning_keyword = settings_data.enable_reasoning_keyword or False
    if settings_data.show_reasoning_main is not None:
        settings.show_reasoning_main = settings_data.show_reasoning_main

    db.commit()
    db.refresh(settings)

    parsed_entity_types = None
    if settings.entity_types:
        try:
            parsed = json.loads(settings.entity_types)
            if isinstance(parsed, list):
                parsed_entity_types = parsed
        except json.JSONDecodeError:
            parsed_entity_types = [t.strip() for t in settings.entity_types.split(",") if t.strip()]

    _adv_for_read2 = settings.advanced_config or {}
    _chunk_min_value2 = _adv_for_read2.get("chunk_min_token_size")
    return APISettingsResponse(
        provider=settings.provider,
        embedding_provider=settings.embedding_provider,
        model=settings.model,
        embedding_model=settings.embedding_model,
        stt_model=settings.stt_model,
        chunk_token_size=settings.chunk_token_size,
        chunk_overlap_token_size=settings.chunk_overlap_token_size,
        chunk_min_token_size=int(_chunk_min_value2) if _chunk_min_value2 is not None else None,
        max_token_for_text_unit=settings.max_token_for_text_unit,
        max_concurrent_docs=settings.max_concurrent_docs,
        concurrent_requests=settings.concurrent_requests,
        concurrent_requests_llm=settings.concurrent_requests_llm,
        concurrent_requests_embedding=settings.concurrent_requests_embedding,
        concurrent_requests_rerank=getattr(settings, "concurrent_requests_rerank", None),
        entity_types=parsed_entity_types,
        extraction_instructions=settings.extraction_instructions,
        dedup_llm_enabled=settings.dedup_llm_enabled,
        dedup_llm_model=settings.dedup_llm_model,
        has_openai_key=bool(settings.openai_api_key),
        has_deepseek_key=bool(settings.deepseek_api_key),
        has_gemini_key=bool(settings.gemini_api_key),
        has_custom_key=bool(settings.custom_api_key),
        custom_api_base_url=settings.custom_api_base_url,
        custom_api_model=settings.custom_api_model,
        has_mimo_key=bool(settings.mimo_api_key),
        mimo_model=settings.mimo_model,
        has_moonshot_key=bool(settings.moonshot_api_key),
        has_anthropic_key=bool(settings.anthropic_api_key),
        has_zai_key=bool(settings.zai_api_key),
        has_jina_key=bool(settings.jina_api_key),
        has_mistral_key=bool(settings.mistral_api_key),
        has_cohere_key=bool(settings.cohere_api_key),
        has_xai_key=bool(settings.xai_api_key),
        has_perplexity_key=bool(settings.perplexity_api_key),
        has_groq_key=bool(settings.groq_api_key),
        has_sambanova_key=bool(settings.sambanova_api_key),
        has_together_key=bool(settings.together_api_key),
        has_fireworks_key=bool(settings.fireworks_api_key),
        has_siliconflow_key=bool(settings.siliconflow_api_key),
        has_huggingface_key=bool(settings.huggingface_api_key),
        has_aws_key=bool(settings.aws_access_key),
        has_azure_key=bool(settings.azure_api_key),
        has_ollama_base_url=bool(settings.ollama_base_url),
        has_openrouter_key=bool(settings.openrouter_api_key),
        has_deepinfra_key=bool(settings.deepinfra_api_key),
        app_script_webhook_url=settings.app_script_webhook_url,
        openai_oauth_connected=bool(settings.openai_access_token),
        openai_oauth_account=settings.openai_account_id,
        default_chat_model=settings.default_chat_model,
        secondary_chat_model=settings.secondary_chat_model,
        default_chat_tokens=settings.default_chat_tokens,
        default_chat_chunks=settings.default_chat_chunks,
        default_prompt_model=settings.default_prompt_model,
        secondary_prompt_model=settings.secondary_prompt_model,
        default_prompt_chunks=settings.default_prompt_chunks,
        keyword_extraction_model=settings.keyword_extraction_model,
        worker_agent_model=settings.worker_agent_model,
        test_llm_model=settings.test_llm_model,
        agent_max_iterations=getattr(settings, "agent_max_iterations", 0) or 0,
        enable_reasoning_main=getattr(settings, "enable_reasoning_main", False) or False,
        enable_reasoning_worker=getattr(settings, "enable_reasoning_worker", False) or False,
        enable_reasoning_keyword=getattr(settings, "enable_reasoning_keyword", False) or False,
        allowed_models=settings_data.allowed_models,
        advanced_config=_mask_custom_profile_keys(settings.advanced_config),
    )


@router.post("/settings/api/test", response_model=APITestResponse)
async def test_api_connection(
    test_data: APITestRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Test API connection with provided credentials"""
    import logging

    from pathyderm.llm import (
        openai_complete_if_cache,
        openrouter_complete_if_cache,
    )

    logger = logging.getLogger(__name__)

    try:
        provider = test_data.provider
        model = test_data.model  # Let each provider block set its own default
        logger.info(f"DEBUG TEST_API: provider={provider}, model={model}")

        # Fallback: load saved keys from DB when frontend sends empty strings
        # (this happens when the UI masks existing keys as ••••••••)
        saved_settings = (
            db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        )
        if saved_settings:
            if not test_data.openai_api_key and saved_settings.openai_api_key:
                test_data.openai_api_key = saved_settings.openai_api_key
            if not test_data.deepseek_api_key and saved_settings.deepseek_api_key:
                test_data.deepseek_api_key = saved_settings.deepseek_api_key
            if not test_data.gemini_api_key and saved_settings.gemini_api_key:
                test_data.gemini_api_key = saved_settings.gemini_api_key
            if not test_data.deepinfra_api_key and saved_settings.deepinfra_api_key:
                test_data.deepinfra_api_key = saved_settings.deepinfra_api_key
            if not test_data.openrouter_api_key and saved_settings.openrouter_api_key:
                test_data.openrouter_api_key = saved_settings.openrouter_api_key
            if not test_data.custom_api_key and saved_settings.custom_api_key:
                test_data.custom_api_key = saved_settings.custom_api_key
            if not test_data.mimo_api_key and saved_settings.mimo_api_key:
                test_data.mimo_api_key = saved_settings.mimo_api_key
            if not test_data.moonshot_api_key and getattr(saved_settings, "moonshot_api_key", None):
                test_data.moonshot_api_key = saved_settings.moonshot_api_key
            if not test_data.anthropic_api_key and getattr(
                saved_settings, "anthropic_api_key", None
            ):
                test_data.anthropic_api_key = saved_settings.anthropic_api_key
            if not test_data.zai_api_key and getattr(saved_settings, "zai_api_key", None):
                test_data.zai_api_key = saved_settings.zai_api_key
            if not test_data.jina_api_key and getattr(saved_settings, "jina_api_key", None):
                test_data.jina_api_key = saved_settings.jina_api_key
            if not test_data.mistral_api_key and getattr(saved_settings, "mistral_api_key", None):
                test_data.mistral_api_key = saved_settings.mistral_api_key
            if not test_data.cohere_api_key and getattr(saved_settings, "cohere_api_key", None):
                test_data.cohere_api_key = saved_settings.cohere_api_key
            if not test_data.xai_api_key and getattr(saved_settings, "xai_api_key", None):
                test_data.xai_api_key = saved_settings.xai_api_key
            if not test_data.perplexity_api_key and getattr(
                saved_settings, "perplexity_api_key", None
            ):
                test_data.perplexity_api_key = saved_settings.perplexity_api_key
            if not test_data.groq_api_key and getattr(saved_settings, "groq_api_key", None):
                test_data.groq_api_key = saved_settings.groq_api_key
            if not test_data.sambanova_api_key and getattr(
                saved_settings, "sambanova_api_key", None
            ):
                test_data.sambanova_api_key = saved_settings.sambanova_api_key
            if not test_data.together_api_key and getattr(saved_settings, "together_api_key", None):
                test_data.together_api_key = saved_settings.together_api_key
            if not test_data.fireworks_api_key and getattr(
                saved_settings, "fireworks_api_key", None
            ):
                test_data.fireworks_api_key = saved_settings.fireworks_api_key
            if not test_data.siliconflow_api_key and getattr(
                saved_settings, "siliconflow_api_key", None
            ):
                test_data.siliconflow_api_key = saved_settings.siliconflow_api_key
            if not test_data.huggingface_api_key and getattr(
                saved_settings, "huggingface_api_key", None
            ):
                test_data.huggingface_api_key = saved_settings.huggingface_api_key
            if not test_data.aws_access_key and getattr(saved_settings, "aws_access_key", None):
                test_data.aws_access_key = saved_settings.aws_access_key
            if not test_data.aws_secret_key and getattr(saved_settings, "aws_secret_key", None):
                test_data.aws_secret_key = saved_settings.aws_secret_key
            if not test_data.aws_region and getattr(saved_settings, "aws_region", None):
                test_data.aws_region = saved_settings.aws_region
            if not test_data.azure_api_key and getattr(saved_settings, "azure_api_key", None):
                test_data.azure_api_key = saved_settings.azure_api_key
            if not test_data.azure_endpoint and getattr(saved_settings, "azure_endpoint", None):
                test_data.azure_endpoint = saved_settings.azure_endpoint
            if not test_data.ollama_base_url and getattr(saved_settings, "ollama_base_url", None):
                test_data.ollama_base_url = saved_settings.ollama_base_url

        # Test connection based on provider
        if provider == "openai":
            api_key = test_data.openai_api_key
            if not api_key:
                return APITestResponse(
                    success=False,
                    message="OpenAI API key is required",
                    details="Please provide an OpenAI API key",
                )

            try:
                result = await openai_complete_if_cache(
                    model=model or test_data.model or "gpt-4o-mini",
                    prompt="Hello",
                    api_key=api_key,
                    base_url="https://api.openai.com/v1",
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="OpenAI connection successful",
                    details=f"Successfully connected to OpenAI API with model {model}",
                )
            except Exception as e:
                error_str = str(e)
                if "401" in error_str or "Unauthorized" in error_str:
                    return APITestResponse(
                        success=False,
                        message="Authentication failed",
                        details="Invalid API key. Please check your OpenAI API key.",
                    )
                elif "APIConnectionError" in error_str or "Connection" in error_str:
                    return APITestResponse(
                        success=False,
                        message="Connection failed",
                        details="Could not connect to OpenAI API. Please check your network connection.",
                    )
                else:
                    return APITestResponse(
                        success=False,
                        message="Connection test failed",
                        details=f"Error: {error_str}",
                    )

        elif provider == "deepseek":
            api_key = test_data.deepseek_api_key
            if not api_key:
                return APITestResponse(
                    success=False,
                    message="DeepSeek API key is required",
                    details="Please provide a DeepSeek API key",
                )

            try:
                result = await openai_complete_if_cache(
                    model=model or "deepseek-chat",
                    prompt="Hello",
                    api_key=api_key,
                    base_url="https://api.deepseek.com/v1",
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="DeepSeek connection successful",
                    details=f"Successfully connected to DeepSeek API with model {model}",
                )
            except Exception as e:
                error_str = str(e)
                if "401" in error_str or "Unauthorized" in error_str:
                    return APITestResponse(
                        success=False,
                        message="Authentication failed",
                        details="Invalid API key. Please check your DeepSeek API key.",
                    )
                elif "APIConnectionError" in error_str or "Connection" in error_str:
                    return APITestResponse(
                        success=False,
                        message="Connection failed",
                        details="Could not connect to DeepSeek API. Please check your network connection.",
                    )
                else:
                    return APITestResponse(
                        success=False,
                        message="Connection test failed",
                        details=f"Error: {error_str}",
                    )

        elif provider == "gemini":
            api_key = test_data.gemini_api_key
            if not api_key:
                return APITestResponse(
                    success=False,
                    message="Gemini API key is required",
                    details="Please provide a Gemini API key",
                )

            try:
                from pathyderm.llm import gemini_complete_if_cache

                result = await gemini_complete_if_cache(
                    model=model or "gemini-pro",
                    prompt="Hello",
                    api_key=api_key,
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="Gemini connection successful",
                    details=f"Successfully connected to Gemini API with model {model}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "openrouter":
            api_key = test_data.openrouter_api_key
            if not api_key:
                return APITestResponse(
                    success=False,
                    message="OpenRouter API key is required",
                    details="Please provide an OpenRouter API key",
                )

            try:
                result = await openrouter_complete_if_cache(
                    model=model or "openai/gpt-3.5-turbo",
                    prompt="Hello",
                    api_key=api_key,
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="OpenRouter connection successful",
                    details=f"Successfully connected to OpenRouter API with model {model}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "custom":
            api_key = test_data.custom_api_key
            base_url = test_data.custom_api_base_url
            target_model = model or test_data.custom_api_model or "gpt-3.5-turbo"

            if not base_url:
                return APITestResponse(
                    success=False,
                    message="Base URL is required",
                    details="Please provide a Base URL for the custom API",
                )

            # Detect rerank endpoints/models so we don't blindly send chat completions
            # to a /rerank endpoint (which only accepts {model, query, documents}).
            base_clean = base_url.rstrip("/")
            base_lower = base_clean.lower()
            model_lower = (target_model or "").lower()
            is_rerank = (
                base_lower.endswith("/rerank")
                or base_lower.endswith("/v1/rerank")
                or "rerank" in model_lower
            )

            try:
                if base_clean.endswith("/compress"):
                    async with (
                        aiohttp.ClientSession() as session,
                        session.post(
                            base_url,
                            json={"prompt": "Hello from PathRAG", "rate": 0.5},
                            timeout=aiohttp.ClientTimeout(total=15),
                        ) as response,
                    ):
                        if response.status >= 400:
                            body = await response.text()
                            raise RuntimeError(f"HTTP {response.status}: {body}")
                        data = await response.json()
                    return APITestResponse(
                        success=True,
                        message="Custom API connection successful",
                        details=f"Successfully connected to {base_url}: {data.get('compressed_prompt') or data.get('compressed_text') or 'OK'}",
                    )

                if is_rerank:
                    if base_lower.endswith("/rerank"):
                        rerank_url = base_url
                    elif base_lower.endswith("/v1"):
                        rerank_url = f"{base_clean}/rerank"
                    else:
                        rerank_url = f"{base_clean}/v1/rerank"
                    headers = {"Content-Type": "application/json"}
                    if api_key:
                        headers["Authorization"] = f"Bearer {api_key}"
                    body = {
                        "model": target_model,
                        "query": "test query",
                        "documents": ["test document one", "test document two"],
                    }
                    async with (
                        aiohttp.ClientSession() as session,
                        session.post(
                            rerank_url,
                            json=body,
                            headers=headers,
                            timeout=aiohttp.ClientTimeout(total=15),
                        ) as response,
                    ):
                        if response.status >= 400:
                            err_body = await response.text()
                            raise RuntimeError(f"HTTP {response.status}: {err_body[:300]}")
                        await response.json()
                    return APITestResponse(
                        success=True,
                        message="Reranker connection successful",
                        details=f"Successfully reached {rerank_url} with model {target_model}",
                    )

                result = await openai_complete_if_cache(
                    model=target_model,
                    prompt="Hello",
                    api_key=api_key,
                    base_url=base_url,
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="Custom API connection successful",
                    details=f"Successfully connected to {base_url} with model {target_model}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "mimo":
            api_key = test_data.mimo_api_key

            if not api_key:
                return APITestResponse(
                    success=False,
                    message="MiMo API key is required",
                    details="Please provide a MiMo API key",
                )

            try:
                # MiMo uses OpenAI compatible API with specific base URL
                result = await openai_complete_if_cache(
                    model=model or test_data.mimo_model or "mimo-v2-flash",
                    prompt="Hello",
                    api_key=api_key,
                    base_url="https://api.xiaomimimo.com/v1",
                    max_tokens=10,
                    extra_body={"thinking": {"type": "disabled"}},
                )
                return APITestResponse(
                    success=True,
                    message="MiMo connection successful",
                    details=f"Successfully connected to MiMo API with model {model or test_data.mimo_model}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "deepinfra":
            api_key = test_data.deepinfra_api_key

            if not api_key:
                return APITestResponse(
                    success=False,
                    message="DeepInfra API key is required",
                    details="Please provide a DeepInfra API key",
                )

            try:
                # DeepInfra uses OpenAI compatible API with specific base URL
                result = await openai_complete_if_cache(
                    model=model or "meta-llama/Meta-Llama-3-8B-Instruct",
                    prompt="Hello",
                    api_key=api_key,
                    base_url="https://api.deepinfra.com/v1/openai",
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="DeepInfra connection successful",
                    details=f"Successfully connected to DeepInfra API with model {model}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider in [
            "moonshot",
            "mistral",
            "xai",
            "perplexity",
            "groq",
            "sambanova",
            "together",
            "fireworks",
            "siliconflow",
        ]:
            base_urls = {
                "moonshot": "https://api.moonshot.cn/v1",
                "mistral": "https://api.mistral.ai/v1",
                "xai": "https://api.x.ai/v1",
                "perplexity": "https://api.perplexity.ai",
                "groq": "https://api.groq.com/openai/v1",
                "sambanova": "https://api.sambanova.ai/v1",
                "together": "https://api.together.xyz/v1",
                "fireworks": "https://api.fireworks.ai/inference/v1",
                "siliconflow": "https://api.siliconflow.cn/v1",
            }
            default_models = {
                "moonshot": "moonshot-v1-8k",
                "mistral": "mistral-tiny",
                "xai": "grok-beta",
                "perplexity": "sonar-small-chat",
                "groq": "llama3-8b-8192",
                "sambanova": "Meta-Llama-3.1-8B-Instruct",
                "together": "meta-llama/Meta-Llama-3-8B-Instruct",
                "fireworks": "accounts/fireworks/models/llama-v3-8b-instruct",
                "siliconflow": "deepseek-ai/DeepSeek-V2.5",
            }
            api_key = getattr(test_data, f"{provider}_api_key", None)

            if not api_key:
                return APITestResponse(
                    success=False,
                    message=f"{provider.capitalize()} API key is required",
                    details=f"Please provide a {provider.capitalize()} API key",
                )

            try:
                # Uses OpenAI compatible API with specific base URL
                result = await openai_complete_if_cache(
                    model=model or default_models.get(provider, "gpt-3.5-turbo"),
                    prompt="Hello",
                    api_key=api_key,
                    base_url=base_urls[provider],
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message=f"{provider.capitalize()} connection successful",
                    details=f"Successfully connected to {provider.capitalize()} API with model {model or default_models.get(provider)}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "huggingface":
            api_key = test_data.huggingface_api_key
            logger.info(
                f"DEBUG HF TEST: api_key present={bool(api_key)}, len={len(api_key) if api_key else 0}"
            )

            if not api_key:
                return APITestResponse(
                    success=False,
                    message="Hugging Face API key is required",
                    details="Please provide a Hugging Face Access Token",
                )

            try:
                # HuggingFace uses its own Hub API — validate token via /api/whoami
                async with aiohttp.ClientSession() as session:
                    headers = {"Authorization": f"Bearer {api_key}"}
                    async with session.get(
                        "https://huggingface.co/api/whoami-v2",
                        headers=headers,
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as resp:
                        logger.info(f"DEBUG HF TEST: whoami status={resp.status}")
                        if resp.status == 200:
                            data = await resp.json()
                            username = data.get("name", "unknown")
                            return APITestResponse(
                                success=True,
                                message="Hugging Face connection successful",
                                details=f"Authenticated as '{username}'. Token is valid.",
                            )
                        else:
                            error_text = await resp.text()
                            logger.warning(f"DEBUG HF TEST: whoami failed: {error_text[:300]}")
                            return APITestResponse(
                                success=False,
                                message="Hugging Face authentication failed",
                                details=f"Status {resp.status}: {error_text[:200]}",
                            )
            except Exception as e:
                logger.error(f"DEBUG HF TEST: exception: {e}")
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "anthropic":
            api_key = test_data.anthropic_api_key

            if not api_key:
                return APITestResponse(
                    success=False,
                    message="Anthropic API key is required",
                    details="Please provide an Anthropic API key",
                )

            try:
                from pathyderm.llm import anthropic_complete_if_cache

                result = await anthropic_complete_if_cache(
                    model=model or "claude-3-haiku-20240307",
                    prompt="Hello",
                    api_key=api_key,
                    max_tokens=10,
                )
                return APITestResponse(
                    success=True,
                    message="Anthropic connection successful",
                    details=f"Successfully connected to Anthropic API with model {model or 'claude-3-haiku-20240307'}",
                )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )

        elif provider == "jina":
            api_key = test_data.jina_api_key

            if not api_key:
                return APITestResponse(
                    success=False,
                    message="Jina API key is required",
                    details="Please provide a Jina API key",
                )

            try:
                # Test Jina connection with an embeddings call
                async with aiohttp.ClientSession() as session:
                    headers = {
                        "Authorization": f"Bearer {api_key}",
                        "Content-Type": "application/json",
                    }
                    payload = {
                        "model": model or "jina-embeddings-v3",
                        "input": ["Hello"],
                    }
                    async with session.post(
                        "https://api.jina.ai/v1/embeddings",
                        headers=headers,
                        json=payload,
                        timeout=aiohttp.ClientTimeout(total=15),
                    ) as resp:
                        if resp.status == 200:
                            return APITestResponse(
                                success=True,
                                message="Jina connection successful",
                                details=f"Successfully connected to Jina API with model {model or 'jina-embeddings-v3'}",
                            )
                        else:
                            error_text = await resp.text()
                            return APITestResponse(
                                success=False,
                                message="Jina connection failed",
                                details=f"Status {resp.status}: {error_text[:200]}",
                            )
            except Exception as e:
                return APITestResponse(
                    success=False,
                    message="Connection test failed",
                    details=f"Error: {e!s}",
                )
        else:
            return APITestResponse(
                success=False,
                message="Invalid provider",
                details=f"Provider '{provider}' is not supported",
            )

    except Exception as e:
        logger.error(f"Error testing API connection: {e}", exc_info=True)
        return APITestResponse(
            success=False,
            message="Unexpected error",
            details=f"An unexpected error occurred: {e!s}",
        )


@router.get("/settings/api/openrouter-models")
async def get_openrouter_models(current_user: User = Depends(get_current_active_user)):
    """Fetch available models from OpenRouter"""
    import aiohttp

    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get("https://openrouter.ai/api/v1/models") as response:
                if response.status == 200:
                    data = await response.json()
                    return {"success": True, "models": data.get("data", [])}
                else:
                    return {
                        "success": False,
                        "message": f"Failed to fetch models: {response.status}",
                    }
    except TimeoutError:
        return {
            "success": False,
            "message": "OpenRouter API timeout (15s). Try again later.",
        }
    except Exception as e:
        return {"success": False, "message": f"Error fetching models: {e!s}"}


@router.get("/settings/api/custom-models")
async def get_custom_models(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Get user's custom OpenRouter models"""
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if settings and settings.custom_openrouter_models:
        try:
            return {"models": json.loads(settings.custom_openrouter_models)}
        except json.JSONDecodeError:
            pass
    return {"models": []}


@router.post("/settings/api/custom-models")
async def save_custom_models(
    data: dict,
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Save user's custom OpenRouter models (list of {id, name})"""
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if not settings:
        settings = UserSettings(user_id=current_user.id)
        db.add(settings)

    models = data.get("models", [])

    # Test new gemini models for oauth compatibility if a token exists
    gemini_oauth_token = getattr(settings, "gemini_oauth_token", None)
    if gemini_oauth_token:
        try:
            from pathyderm.llm import gemini_complete_if_cache

            api_key = f"oauth:{gemini_oauth_token}"
            for model in models:
                if model.get("provider") == "gemini" and "oauth_compatible" not in model:
                    try:
                        await gemini_complete_if_cache(
                            model=model["id"],
                            prompt="hi",
                            api_key=api_key,
                            max_tokens=1,
                        )
                        model["oauth_compatible"] = True
                    except Exception as e:
                        import logging

                        logging.getLogger(__name__).warning(
                            f"OAuth test failed for {model['id']}: {e}"
                        )
                        model["oauth_compatible"] = False
        except Exception as err:
            import logging

            logging.getLogger(__name__).error(f"Failed to run OAuth tests: {err}")

    settings.custom_openrouter_models = json.dumps(models)
    db.commit()
    return {"success": True, "models": models}


@router.get("/settings/api/models")
async def get_models(
    provider: str,
    api_key: str = None,
    base_url: str = None,
    model_type: str = "chat",  # "chat" or "embedding"
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """List available models for the specified provider"""
    settings = None

    # If API key not provided, try to get from saved settings
    if not api_key:
        settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        if settings:
            if provider == "openai":
                api_key = settings.openai_api_key
            elif provider == "deepseek":
                api_key = settings.deepseek_api_key
            elif provider == "gemini":
                api_key = settings.gemini_api_key
            elif provider == "openrouter":
                api_key = settings.openrouter_api_key
            elif provider == "custom":
                api_key = settings.custom_api_key
                if not base_url:
                    base_url = settings.custom_api_base_url
            elif provider == "mimo":
                api_key = settings.mimo_api_key
            elif provider == "deepinfra":
                api_key = settings.deepinfra_api_key
            elif provider == "moonshot":
                api_key = settings.moonshot_api_key
            elif provider == "anthropic":
                api_key = settings.anthropic_api_key
            elif provider == "jina":
                api_key = settings.jina_api_key
            elif provider == "mistral":
                api_key = settings.mistral_api_key
            elif provider == "cohere":
                api_key = settings.cohere_api_key
            elif provider == "xai":
                api_key = settings.xai_api_key
            elif provider == "perplexity":
                api_key = settings.perplexity_api_key
            elif provider == "groq":
                api_key = settings.groq_api_key
            elif provider == "sambanova":
                api_key = settings.sambanova_api_key
            elif provider == "together":
                api_key = settings.together_api_key
            elif provider == "fireworks":
                api_key = settings.fireworks_api_key
            elif provider == "siliconflow":
                api_key = settings.siliconflow_api_key
            elif provider == "huggingface":
                api_key = settings.huggingface_api_key
            elif provider == "aws":
                api_key = settings.aws_access_key
            elif provider == "azure":
                api_key = settings.azure_api_key
            elif provider == "ollama":
                base_url = settings.ollama_base_url

    if not api_key and provider not in ["custom", "jina", "openrouter", "ollama"]:
        # For some providers we might want to return a public list if no key (like OpenRouter public?)
        # But usually we need auth.
        if provider == "openrouter":
            pass  # Continue, as we can fetch public list maybe? Or just fail.
            # OpenRouter public list doesn't need key.
        else:
            return {"models": []}

    models = []

    try:
        if provider == "openai":
            client = AsyncOpenAI(api_key=api_key)
            response = await client.models.list()
            # Return absolutely all models without any filtering
            models = [m.id for m in response.data]
            models.sort(reverse=True)

        elif provider == "deepseek":
            client = AsyncOpenAI(api_key=api_key, base_url="https://api.deepseek.com")
            response = await client.models.list()
            models = [m.id for m in response.data]

        elif provider == "gemini":
            # Use new SDK client
            client = genai.Client(api_key=api_key)
            # List models - iterator
            m_pager = client.models.list()
            # Filter for generateContent support
            # The model object has .name (e.g. "models/gemini-1.5-flash") and .supported_actions
            # supported_actions might include "generateContent"
            models = []

            target_method = "embedContent" if model_type == "embedding" else "generateContent"

            for m in m_pager:
                # Check for support
                # Note: m.supported_generation_methods usually exists in older sdk, here it might be different.
                # Let's check attributes of Model object in google-genai v1.
                # Assuming standard behavior or just listing all "gemini" models.
                if "gemini" in m.name.lower() or "embedding" in m.name.lower():
                    models.append(m.name.replace("models/", ""))
            models.sort()

        elif provider == "openrouter":
            async with (
                aiohttp.ClientSession() as session,
                session.get("https://openrouter.ai/api/v1/models") as response,
            ):
                if response.status == 200:
                    data = await response.json()
                    models = [m["id"] for m in data.get("data", [])]
                    # Sort by popularity or name? Name for now.
                    models.sort()

        elif provider == "mimo":
            # MiMo (Xiaomi) - assuming OpenAI compatible
            client = AsyncOpenAI(api_key=api_key, base_url="https://api.xiaomimimo.com/v1")
            response = await client.models.list()
            models = [m.id for m in response.data]

        elif provider == "deepinfra":
            client = AsyncOpenAI(api_key=api_key, base_url="https://api.deepinfra.com/v1/openai")
            response = await client.models.list()
            models = [m.id for m in response.data]

        elif provider == "custom":
            if base_url:
                _base = base_url.rstrip("/")
                if _base.endswith("/compress"):
                    health_url = _base.rsplit("/", 1)[0] + "/health"
                    async with (
                        aiohttp.ClientSession() as session,
                        session.get(
                            health_url,
                            timeout=aiohttp.ClientTimeout(total=15),
                        ) as response,
                    ):
                        if response.status == 200:
                            data = await response.json()
                            model_name = (
                                data.get("model")
                                or data.get("model_name")
                                or data.get("MODEL_NAME")
                            )
                            if model_name:
                                models = [str(model_name).rstrip("/").split("/")[-1]]
                    if not models and settings and settings.custom_api_model:
                        models = [settings.custom_api_model]
                else:
                    client = AsyncOpenAI(api_key=api_key or "dummy", base_url=base_url)
                    response = await client.models.list()
                    models = [m.id for m in response.data]

        elif provider == "jina":
            async with aiohttp.ClientSession() as session:
                headers = {}
                if api_key and api_key != "dummy":
                    headers["Authorization"] = f"Bearer {api_key}"
                async with session.get(
                    "https://api.jina.ai/v1/models", headers=headers
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        models = [m["id"] for m in data.get("data", [])]
                        models.sort()

        elif provider in [
            "moonshot",
            "mistral",
            "xai",
            "perplexity",
            "groq",
            "sambanova",
            "together",
            "fireworks",
            "siliconflow",
        ]:
            base_urls = {
                "moonshot": "https://api.moonshot.cn/v1",
                "mistral": "https://api.mistral.ai/v1",
                "xai": "https://api.x.ai/v1",
                "perplexity": "https://api.perplexity.ai",
                "groq": "https://api.groq.com/openai/v1",
                "sambanova": "https://api.sambanova.ai/v1",
                "together": "https://api.together.xyz/v1",
                "fireworks": "https://api.fireworks.ai/inference/v1",
                "siliconflow": "https://api.siliconflow.cn/v1",
            }
            client = AsyncOpenAI(api_key=api_key, base_url=base_urls[provider])
            response = await client.models.list()
            models = [m.id for m in response.data]
            models.sort()

        elif provider == "huggingface":
            # HuggingFace doesn't support OpenAI /v1/models — use Hub API to list
            # text-generation models available via Inference Providers
            async with aiohttp.ClientSession() as session:
                headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
                hub_url = (
                    "https://huggingface.co/api/models"
                    "?pipeline_tag=text-generation"
                    "&inference_provider=all"
                    "&sort=likes"
                    "&direction=-1"
                    "&limit=200"
                )
                if model_type == "embedding":
                    hub_url = (
                        "https://huggingface.co/api/models"
                        "?pipeline_tag=feature-extraction"
                        "&inference_provider=all"
                        "&sort=likes"
                        "&direction=-1"
                        "&limit=100"
                    )
                async with session.get(
                    hub_url,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=20),
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        models = [m["id"] for m in data if isinstance(m, dict) and "id" in m]
                        models.sort()

        elif provider == "anthropic":
            async with aiohttp.ClientSession() as session:
                headers = {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
                async with session.get(
                    "https://api.anthropic.com/v1/models", headers=headers
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        models = [m["id"] for m in data.get("data", [])]
                        models.sort()

        elif provider == "cohere":
            async with aiohttp.ClientSession() as session:
                headers = {"Authorization": f"Bearer {api_key}"}
                async with session.get(
                    "https://api.cohere.ai/v1/models", headers=headers
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        models = [m["name"] for m in data.get("models", [])]
                        models.sort()

        elif provider == "ollama":
            if base_url:
                _base = base_url.rstrip("/")
                if _base.endswith("/v1"):
                    _base = _base[:-3]
                async with aiohttp.ClientSession() as session:
                    async with session.get(f"{_base}/api/tags") as response:
                        if response.status == 200:
                            data = await response.json()
                            models = [m["name"] for m in data.get("models", [])]
                            models.sort()

        elif provider == "azure":
            if base_url:
                _base = base_url.rstrip("/")
                async with aiohttp.ClientSession() as session:
                    headers = {"api-key": api_key}
                    async with session.get(
                        f"{_base}/openai/models?api-version=2024-02-01", headers=headers
                    ) as response:
                        if response.status == 200:
                            data = await response.json()
                            models = [m["id"] for m in data.get("data", [])]
                            models.sort()

    except Exception:
        # If any error, just return empty list or log
        # print(f"Error fetching models for {provider}: {e}")
        pass

    return {"models": models}


@router.get("/settings/api/providers")
async def get_available_providers(
    model_type: str = "chat",  # "chat" or "embedding"
    include_all: bool = False,  # Pass True from Settings page
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """
    Get a hierarchical list of all supported providers and their models.
    """
    if include_all:
        chat_provs = ModelRegistry.get_providers()
        emb_provs = ModelRegistry.get_embedding_providers()
        stt_provs = ModelRegistry.get_stt_providers()

        all_provs = {p.id: p for p in chat_provs}
        for p_list in [emb_provs, stt_provs]:
            for p in p_list:
                if p.id in all_provs:
                    existing_model_ids = {m.id for m in all_provs[p.id].models}
                    for m in p.models:
                        if m.id not in existing_model_ids:
                            all_provs[p.id].models.append(m)
                else:
                    all_provs[p.id] = p
        providers = list(all_provs.values())
    else:
        if model_type == "embedding":
            providers = ModelRegistry.get_embedding_providers()
        elif model_type == "stt":
            providers = ModelRegistry.get_stt_providers()
        else:
            providers = ModelRegistry.get_providers()

    providers_data = [p.model_dump() for p in providers]

    settings = None
    if model_type == "chat":
        settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()

    # Merge user-added custom models (stored historically in custom_openrouter_models)
    if model_type != "embedding":
        if settings is None:
            settings = (
                db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
            )
        if settings and settings.custom_openrouter_models:
            try:
                custom_models = json.loads(settings.custom_openrouter_models)
                if custom_models:
                    for cm in custom_models:
                        target_provider_id = cm.get("provider", "openrouter")
                        target_provider = next(
                            (p for p in providers_data if p.get("id") == target_provider_id),
                            None,
                        )
                        if target_provider:

                            def _normalize_base_url(value):
                                return str(value or "").strip().rstrip("/")

                            if target_provider_id == "custom":
                                existing_keys = {
                                    (
                                        m.get("id"),
                                        _normalize_base_url(m.get("base_url")),
                                    )
                                    for m in target_provider.get("models", [])
                                }
                                model_key = (
                                    cm.get("id"),
                                    _normalize_base_url(cm.get("base_url")),
                                )
                            else:
                                existing_keys = {
                                    (m.get("id"), "") for m in target_provider.get("models", [])
                                }
                                model_key = (cm.get("id"), "")

                            if cm.get("id") and model_key not in existing_keys:
                                target_provider["models"].append(
                                    {
                                        "id": cm["id"],
                                        "name": cm.get("name", cm["id"]),
                                        "context_window": cm.get("context_window", 128000),
                                        "supports_vision": cm.get("supports_vision", False),
                                        "supports_function_calling": True,
                                        "base_url": cm.get("base_url"),
                                    }
                                )
            except json.JSONDecodeError:
                pass

        if settings:
            profiles = []
            if isinstance(settings.advanced_config, dict):
                profiles = settings.advanced_config.get("custom_model_profiles") or []
            if not profiles and (settings.custom_api_base_url or settings.custom_api_model):
                profiles = [
                    {
                        "base_url": settings.custom_api_base_url,
                        "model": settings.custom_api_model,
                    }
                ]

            custom_provider = next(
                (p for p in providers_data if p.get("id") == "custom"),
                None,
            )
            if custom_provider:

                def _normalize_base_url(value):
                    return str(value or "").strip().rstrip("/")

                existing_keys = {
                    (
                        m.get("id"),
                        _normalize_base_url(m.get("base_url")),
                    )
                    for m in custom_provider.get("models", [])
                }
                for profile in profiles:
                    if not isinstance(profile, dict):
                        continue
                    model_id = str(profile.get("model") or "").strip()
                    base_url = str(profile.get("base_url") or "").strip()
                    if not model_id or not base_url:
                        continue
                    model_key = (model_id, _normalize_base_url(base_url))
                    if model_key in existing_keys:
                        continue
                    custom_provider.setdefault("models", []).append(
                        {
                            "id": model_id,
                            "name": model_id,
                            "context_window": 128000,
                            "supports_vision": False,
                            "supports_function_calling": True,
                            "base_url": base_url,
                        }
                    )
                    existing_keys.add(model_key)

    # Filter by allowed_models
    if not include_all and model_type == "chat":
        if settings and settings.allowed_models:
            try:
                allowed_models_list = json.loads(settings.allowed_models)

                # Always include custom OpenRouter models in the allowed set
                # so they are never filtered out after being added by the user
                if settings.custom_openrouter_models:
                    try:
                        custom_models = json.loads(settings.custom_openrouter_models)
                        custom_ids = {cm.get("id") for cm in custom_models if cm.get("id")}
                        allowed_models_list = list(set(allowed_models_list) | custom_ids)
                    except json.JSONDecodeError:
                        pass

                if isinstance(settings.advanced_config, dict):
                    custom_profile_ids = {
                        profile.get("model")
                        for profile in settings.advanced_config.get("custom_model_profiles", [])
                        if isinstance(profile, dict) and profile.get("model")
                    }
                    allowed_models_list = list(set(allowed_models_list) | custom_profile_ids)

                allowed_models_lower = {str(x).lower() for x in allowed_models_list}
                allowed_models_lower.add("custom-model")
                for provider in providers_data:
                    provider["models"] = [
                        m
                        for m in provider.get("models", [])
                        if str(m.get("id", "")).lower() in allowed_models_lower
                    ]
            except json.JSONDecodeError:
                pass

    return {"providers": providers_data}


@router.get("/settings/reranker-models")
async def list_reranker_models_endpoint(
    current_user: User = Depends(get_current_active_user),
    db: Session = Depends(get_db),
):
    """Lists the curated catalogue of cross-encoders available for reranking.

    Used by dropdown in Settings → Engine. Each item brings metadata
    (params, ram, language, speed, notes) for UI to display tooltip.

    No API key required — all models are HuggingFace offline
    Device (GPU vs CPU) is decided on runtime in
    load moment: GPU if VRAM free, or CPU.
    """
    from pathyderm.retrieval.reranker_catalog import list_reranker_models

    models = list_reranker_models()
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    profiles = []
    if settings and isinstance(settings.advanced_config, dict):
        profiles = settings.advanced_config.get("custom_model_profiles") or []
    if settings and not profiles and (settings.custom_api_base_url or settings.custom_api_model):
        profiles = [
            {
                "id": "default",
                "label": "Custom 1",
                "base_url": settings.custom_api_base_url,
                "model": settings.custom_api_model,
                "api_key": settings.custom_api_key,
            }
        ]
    for idx, profile in enumerate(profiles):
        if not isinstance(profile, dict):
            continue
        profile_id = profile.get("id") or f"custom_{idx + 1}"
        model_name = profile.get("model") or profile.get("label") or f"Custom {idx + 1}"
        models.append(
            {
                "id": f"custom:{profile_id}",
                "name": f"{model_name} — Custom API",
                "params_m": 0,
                "ram_mb": 0,
                "multilingual": True,
                "speed_tag": "custom",
                "notes": "Perfil configurado em Custom Protocol. Pode apontar para qualquer endpoint de rerank compatível.",
                "kind": "api",
                "provider": "custom",
            }
        )
    return {"models": models}


from pathyderm.lib.prompts import SYSTEM_PROMPTS_REGISTRY

from .schemas import SystemPromptUpdate


@router.get("/settings/prompts")
async def get_system_prompts(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_active_user)
):
    """Get all available system prompts with their current (or default) values."""
    custom_prompts = db.query(SystemPrompt).filter(SystemPrompt.user_id == current_user.id).all()
    custom_map = {p.name: p.content for p in custom_prompts}

    result = []

    # Add important SYSTEM_PROMPTS_REGISTRY keys
    for key, value in SYSTEM_PROMPTS_REGISTRY.items():
        if not isinstance(value, str):
            continue

        cat = "Extra"
        if "AGENT_MAIN" in key:
            cat = "Orchestrator"
        elif "WORKER" in key:
            cat = "Workers"

        is_custom = key in custom_map
        content = custom_map.get(key, value)

        result.append({"name": key, "category": cat, "content": content, "is_custom": is_custom})

    # Add important PROMPTS keys.
    # citation_rules and naive_rag_response have been removed: no call-site
    # The backend reads these keys, so the studio's override never made it to the agent.
    prompt_keys = [
        "citation_rules_agent",
        "entity_extraction",
        "rag_response",
        "keywords_extraction",
        "general_chat_response",
        "rag_context_template",
        "fail_response",
        "similarity_check",
        "entity_resolution_check",
        "summarize_entity_descriptions",
        "entiti_continue_extraction",
        "entiti_if_loop_extraction",
    ]

    for key in prompt_keys:
        if key in PROMPTS and isinstance(PROMPTS[key], str):
            value = PROMPTS[key]
            cat = "Rules"

            is_custom = key in custom_map
            content = custom_map.get(key, value)

            result.append(
                {"name": key, "category": cat, "content": content, "is_custom": is_custom}
            )

    return result

    return result


@router.put("/settings/prompts/{prompt_name}")
async def update_system_prompt(
    prompt_name: str,
    payload: SystemPromptUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Override a system prompt."""
    prompt = (
        db.query(SystemPrompt)
        .filter(SystemPrompt.user_id == current_user.id, SystemPrompt.name == prompt_name)
        .first()
    )

    if not prompt:
        prompt = SystemPrompt(user_id=current_user.id, name=prompt_name, category="Extra")
        db.add(prompt)

    prompt.content = payload.content
    db.commit()
    return {"status": "success"}


@router.delete("/settings/prompts/{prompt_name}")
async def delete_system_prompt(
    prompt_name: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Restore a system prompt to its default."""
    prompt = (
        db.query(SystemPrompt)
        .filter(SystemPrompt.user_id == current_user.id, SystemPrompt.name == prompt_name)
        .first()
    )

    if prompt:
        db.delete(prompt)
        db.commit()

    return {"status": "success"}


@router.get("/model-capability")
async def get_model_capability(
    provider: str,
    model: str = "",
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Returns if the template supports agent mode based on estimated size.

    Used by the frontend to disable the Agent button when template
    is too small (< 3B) for reliable tool-calling.
    """
    from pathyderm.retrieval.preflight import estimate_model_capability

    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()

    cfg = {
        "provider": provider,
        "model": model or (settings.model if settings else ""),
        "custom_api_base_url": settings.custom_api_base_url if settings else "",
        "custom_api_key": settings.custom_api_key if settings else "",
        "custom_api_model": model or (settings.custom_api_model if settings else ""),
    }

    cap = estimate_model_capability(cfg)
    est_params = cap.get("est_params_b", 0.0)
    agent_min_params = 3.0

    return {
        "agent_capable": est_params >= agent_min_params,
        "est_params_b": est_params,
        "model": model or cfg.get("model", ""),
        "provider": provider,
    }

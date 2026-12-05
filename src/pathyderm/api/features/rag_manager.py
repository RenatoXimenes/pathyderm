"""
PathRAG Manager - Centralized management of PathRAG instances
"""

import json
import logging
import os
import time

from sqlalchemy.orm import Session

from pathyderm.db.orm import Folder, UserSettings
from pathyderm.llm import (
    gemini_complete_if_cache,
    openai_complete,
    openai_complete_if_cache,
    openai_embedding,
    openrouter_complete_if_cache,
)
from pathyderm.pipelines.pathrag import PathRAG

logger = logging.getLogger("PathRAG")

# Setup a working directory for PathRAG.
WORKING_DIR = os.getenv("WORKING_DIR", os.path.join(os.getcwd(), "data"))
if not os.path.exists(WORKING_DIR):
    os.mkdir(WORKING_DIR)

# Global PathRAG instance (fallback, uses env vars)
_rag_instance = None


def get_rag_instance():
    """
    Get the current PathRAG instance, initializing it if necessary.
    This uses environment variables for API keys.
    """
    global _rag_instance

    if _rag_instance is None:
        logger.info("Initializing PathRAG instance...")
        _rag_instance = PathRAG(
            working_dir=WORKING_DIR,
            llm_model_func=openai_complete,
            kv_storage="PostgresKVStorage",
            vector_storage="PostgresVectorDBStorage",
            graph_storage="PostgresGraphStorage",
        )
        logger.info("PathRAG instance initialized successfully")

    return _rag_instance


def get_user_rag_instance(
    db: Session,
    user_id: int,
    llm_override: dict = None,
    embedding_override: dict = None,
    namespace: str | None = None,
    entity_types_override: list | None = None,
    fact_triples_override: str | None = None,
    rag_enabled: bool = True,
    pathrag_enabled: bool = True,
):
    """
    Get a PathRAG instance configured with the user's API settings, optionally overridden.
    """

    def _parse_entity_types(raw: str) -> list:
        if not raw:
            return []
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return parsed
        except json.JSONDecodeError:
            pass
        return [t.strip() for t in raw.split(",") if t.strip()]

    try:
        # Get user settings
        settings = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()

        if not settings:
            # No settings, use default instance
            logger.warning(f"No settings found for user {user_id}")
            raise ValueError(
                f"No settings found for user {user_id}. Please configure your API keys in the Settings page."
            )
    except ValueError:
        raise
    except Exception as e:
        logger.error(f"Error querying user settings for user {user_id}: {e}")
        raise ValueError("Unable to resolve user settings") from e

    folder = None
    if namespace and namespace not in ("default", "*", "root"):
        try:
            folder_id = int(namespace)
        except ValueError:
            raise ValueError("Invalid folder namespace")

        folder = db.query(Folder).filter(Folder.id == folder_id, Folder.user_id == user_id).first()
        if not folder:
            raise ValueError(f"Folder {folder_id} not found or access denied")

    # ... (omitted helper functions)

    # ... (omitted API key retrieval logic)

    # Create PathRAG instance with user's configuration
    try:
        logger.info(
            f"DEBUG: Creating PathRAG instance. Provider: {provider}, Model: {model}, BaseURL: {base_url}"
        )
        logger.info(
            f"Creating PathRAG instance for user {user_id} with LLM provider {provider} and Embedding provider {embedding_provider} (Namespace: {namespace})"
        )
        addon_params = {}
        if entity_types_override:
            addon_params["entity_types"] = entity_types_override
        elif settings.entity_types:
            addon_params["entity_types"] = _parse_entity_types(settings.entity_types)

        # If namespace is provided, pass it to storage configs via addon_params or directly if PathRAG supports it.
        # PathRAG constructor doesn't take 'namespace' directly, but it passes kwargs to storage?
        # Let's check PathRAG.__init__ signature.
        # Assuming PathRAG passes **kwargs to storage or we need to configure storage manually.
        # Wait, PathRAG takes 'namespace' argument? Let's check PathRAG.py first.
        # If not, we might need to pass it via storage config.

        # Let's assume for now we can pass it, but I should verify PathRAG.py.
        # Actually, looking at previous context, PathRAG seems to use namespace in storage.
        # Let's check PathRAG.py signature in next step if needed.
        # But for now, let's pass it if supported.

        # Actually, I should verify PathRAG.py before applying this change to be sure.
        pass
    except Exception:
        pass

    # Helper function to clean Azure endpoint URL

    # Create wrapper functions that use user's API keys
    # PathRAG expects functions with signature: (prompt, system_prompt=None, history_messages=None, **kwargs)
    def create_llm_func(
        provider: str,
        model: str,
        api_key: str = None,
        base_url: str = None,
        api_version: str = None,
    ):
        """Create an LLM function with user's API keys that matches PathRAG's expected signature"""
        if provider in ("openai", "openai_oauth"):

            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    # Pop api_key and base_url if present in kwargs to avoid duplicates
                    kwargs.pop("api_key", None)
                    kwargs.pop("base_url", None)
                    # Pop model if present to avoid duplicates
                    kwargs.pop("model", None)
                    # Pop provider if present to avoid duplicates
                    kwargs.pop("provider", None)

                    target_url = base_url or "https://api.openai.com/v1"
                    masked_key = (
                        f"{api_key[:4]}...{api_key[-4:]}"
                        if api_key and len(api_key) > 8
                        else "None"
                    )
                    logger.info(
                        f"DEBUG: Connecting to OpenAI API at {target_url} with key {masked_key} using model {model}"
                    )

                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    result = await openai_complete_if_cache(
                        model=model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=api_key,
                        base_url=target_url,
                        **kwargs,
                    )

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    error_msg = str(e)
                    logger.error(
                        f"OpenAI Connection Error: {error_msg} (URL: {base_url or 'default'})"
                    )
                    if "APIConnectionError" in error_msg or "Connection" in error_msg:
                        if not api_key:
                            raise ValueError(
                                "OpenAI API key is missing. Please configure it in Settings."
                            )
                        raise ConnectionError(
                            f"Failed to connect to OpenAI API at {base_url or 'default'}. Check your API key and network connection."
                        )
                    raise

            return llm_func
        elif provider == "custom":
            # Custom OpenAI-compatible API
            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    # Pop api_key and base_url if present in kwargs to avoid duplicates
                    kwargs.pop("api_key", None)
                    kwargs.pop("base_url", None)
                    # Pop model and provider if present to avoid duplicates
                    kwargs.pop("model", None)
                    kwargs.pop("provider", None)

                    masked_key = (
                        f"{api_key[:4]}...{api_key[-4:]}"
                        if api_key and len(api_key) > 8
                        else "None"
                    )
                    logger.info(
                        f"DEBUG: Calling Custom API at {base_url} with model {model} and key {masked_key}..."
                    )
                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    result = await openai_complete_if_cache(
                        model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=api_key,
                        base_url=base_url,  # Use provided base_url
                        timeout=300.0,  # Allow slow local models time for large contexts
                        **kwargs,
                    )
                    logger.info(f"DEBUG: Custom API call finished. Result length: {len(result)}")

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    logger.error(f"DEBUG: Custom API call failed: {e}")
                    error_msg = str(e)
                    if "APIConnectionError" in error_msg or "Connection" in error_msg:
                        if not api_key:
                            # Some local LLMs don't require a key, but if one was expected...
                            # Actually, for custom, we just pass what we have.
                            pass
                        raise ConnectionError(
                            f"Failed to connect to Custom API at {base_url}. Check your settings and network connection."
                        )
                    raise

            return llm_func
        elif provider == "deepseek":
            # DeepSeek uses OpenAI-compatible API
            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    # Pop api_key and base_url if present in kwargs to avoid duplicates
                    kwargs.pop("api_key", None)
                    kwargs.pop("base_url", None)
                    kwargs.pop("model", None)
                    kwargs.pop("provider", None)

                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    logger.info(f"DEBUG: Connecting to DeepSeek API with model {model}")
                    result = await openai_complete_if_cache(
                        model=model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=api_key,
                        base_url=base_url or "https://api.deepseek.com",
                        **kwargs,
                    )

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    error_msg = str(e)
                    if "APIConnectionError" in error_msg or "Connection" in error_msg:
                        if not api_key:
                            raise ValueError(
                                "DeepSeek API key is missing. Please configure it in Settings."
                            )
                        raise ConnectionError(
                            "Failed to connect to DeepSeek API. Check your API key and network connection."
                        )
                    raise

            return llm_func
        elif provider in ("gemini", "google_oauth"):

            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    kwargs.pop("api_key", None)
                    kwargs.pop("model", None)
                    kwargs.pop("provider", None)

                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    result = await gemini_complete_if_cache(
                        model=model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=api_key,
                        **kwargs,
                    )

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    error_msg = str(e)
                    if not api_key:
                        raise ValueError(
                            "Gemini API key is missing. Please configure it in Settings."
                        )
                    raise

            return llm_func
        elif provider == "openrouter":

            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    # Pop api_key and base_url if present in kwargs to avoid duplicates
                    kwargs.pop("api_key", None)
                    kwargs.pop("base_url", None)
                    kwargs.pop("model", None)
                    kwargs.pop("provider", None)

                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    result = await openrouter_complete_if_cache(
                        model=model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=api_key,
                        **kwargs,
                    )

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    error_msg = str(e)
                    if not api_key:
                        raise ValueError(
                            "OpenRouter API key is missing. Please configure it in Settings."
                        )
                    raise

            return llm_func
        elif provider == "mimo":
            # MiMo uses OpenAI-compatible API with specific extra_body
            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    kwargs.pop("api_key", None)
                    kwargs.pop("base_url", None)
                    kwargs.pop("model", None)
                    kwargs.pop("provider", None)

                    # Ensure API key is present
                    current_api_key = api_key
                    if not current_api_key:
                        current_api_key = os.getenv("MIMO_API_KEY")

                    if current_api_key:
                        # Sanitize key: strip whitespace and ensure ascii
                        current_api_key = current_api_key.strip()
                        if not current_api_key.isascii():
                            logger.warning(
                                "MiMo API Key contains non-ASCII characters. Attempting to sanitize."
                            )
                            current_api_key = current_api_key.encode("ascii", "ignore").decode(
                                "ascii"
                            )

                    req_id = id(prompt) % 10000
                    logger.info(
                        f"DEBUG: [Req {req_id}] Starting MiMo API call. Prompt len: {len(prompt)}"
                    )
                    t0 = time.time()

                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    result = await openai_complete_if_cache(
                        model=model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=current_api_key,
                        base_url="https://api.xiaomimimo.com/v1",
                        extra_body={"thinking": {"type": "disabled"}},  # As per docs
                        **kwargs,
                    )

                    duration = time.time() - t0
                    logger.info(f"DEBUG: [Req {req_id}] Finished MiMo API call in {duration:.2f}s")

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    logger.error(f"MiMo API Error: {e!s}")
                    error_msg = str(e)
                    if not api_key:
                        raise ValueError(
                            "MiMo API key is missing. Please configure it in Settings."
                        )
                    raise

            return llm_func
        elif provider == "deepinfra":
            # DeepInfra uses OpenAI-compatible API with specific base URL
            async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
                history_messages = history_messages or []
                try:
                    # Handle keyword_extraction if present
                    keyword_extraction = kwargs.pop("keyword_extraction", False)
                    kwargs.pop("api_key", None)
                    kwargs.pop("base_url", None)
                    kwargs.pop("model", None)
                    kwargs.pop("provider", None)

                    # Force rigid fast JSON for keyword extraction
                    if keyword_extraction:
                        kwargs["response_format"] = {"type": "json_object"}
                        if "max_tokens" not in kwargs:
                            kwargs["max_tokens"] = 512
                        _mdl = model.lower()
                        _temp_restricted = (
                            (_mdl.startswith("o") and ("o1" in _mdl or "o3" in _mdl))
                            or "reason" in _mdl
                            or "think" in _mdl
                            or "flash-lite" in _mdl
                        )
                        if "temperature" not in kwargs and not _temp_restricted:
                            kwargs["temperature"] = 0.01

                    logger.info(f"DEBUG: Connecting to DeepInfra API with model {model}")
                    result = await openai_complete_if_cache(
                        model=model,
                        prompt=prompt,
                        system_prompt=system_prompt,
                        history_messages=history_messages,
                        api_key=api_key,
                        base_url=base_url or "https://api.deepinfra.com/v1/openai",
                        **kwargs,
                    )

                    if keyword_extraction:
                        from pathyderm.lib.utils import (
                            locate_json_string_body_from_string,
                        )

                        return locate_json_string_body_from_string(result)
                    return result
                except Exception as e:
                    error_msg = str(e)
                    logger.error(f"DeepInfra API Error: {error_msg}")
                    if not api_key:
                        raise ValueError(
                            "DeepInfra API key is missing. Please configure it in Settings."
                        )
                    raise

            return llm_func
        else:
            # Fallback to default
            return openai_complete

    def create_null_llm_func():
        """Create a null LLM function that returns empty results (skips extraction)"""

        async def llm_func(prompt, system_prompt=None, history_messages=None, **kwargs):
            history_messages = history_messages or []
            # Handle keyword_extraction if present
            keyword_extraction = kwargs.pop("keyword_extraction", False)

            if keyword_extraction:
                # Return empty JSON object string for entity extraction
                return "{}"
            # Return empty string for other calls
            return ""

        return llm_func

    def create_embedding_func(
        provider: str,
        model: str,
        api_key: str = None,
        base_url: str = None,
        api_version: str = None,
    ):
        """Create an embedding function with user's API keys"""
        from pathyderm.lib.utils import wrap_embedding_func_with_attrs

        # Determine embedding dimension based on model
        embedding_dim = 1536
        if model == "text-embedding-3-large":
            embedding_dim = 3072
        elif model == "Qwen/Qwen3-Embedding-4B":
            embedding_dim = 1024  # Matryoshka MRL truncation (native 2560 → 1024)
        elif model == "Qwen/Qwen3-Embedding-8B":
            embedding_dim = 4096
        elif provider == "jina":
            if model == "jina-embeddings-v3":
                embedding_dim = 1024
            else:
                embedding_dim = 768
        elif provider == "gemini":
            embedding_dim = 768

        # Matryoshka truncation: tell API to return reduced dimensions for MRL-trained models
        _truncate_dim = 1024 if model == "Qwen/Qwen3-Embedding-4B" else None

        if (
            provider in ("openai", "openai_oauth")
            or provider == "deepseek"
            or provider == "openrouter"
            or provider == "deepinfra"
            or provider == "jina"
        ):
            # DeepSeek, OpenRouter, DeepInfra, and Jina use OpenAI-compatible embedding API
            if provider in ("openai", "openai_oauth"):
                actual_base_url = base_url or "https://api.openai.com/v1"
            elif provider == "deepseek":
                actual_base_url = base_url or "https://api.deepseek.com/v1"
            elif provider == "deepinfra":
                actual_base_url = base_url or "https://api.deepinfra.com/v1/openai"
            elif provider == "jina":
                actual_base_url = base_url or "https://api.jina.ai/v1"
            else:  # openrouter
                actual_base_url = base_url or "https://openrouter.ai/api/v1"

            @wrap_embedding_func_with_attrs(
                embedding_dim=embedding_dim, max_token_size=8191, model_name=model
            )
            async def embedding_func(texts, **kwargs):
                return await openai_embedding(
                    texts=texts,
                    model=model,
                    api_key=api_key,
                    base_url=actual_base_url,
                    dimensions=_truncate_dim,
                    **kwargs,
                )

            return embedding_func
        elif provider in ("gemini", "google_oauth"):

            @wrap_embedding_func_with_attrs(
                embedding_dim=embedding_dim, max_token_size=2048, model_name=model
            )
            async def embedding_func(texts, **kwargs):
                return await gemini_embedding(texts=texts, model=model, api_key=api_key, **kwargs)

            return embedding_func
        elif provider == "custom":
            # Custom uses OpenAI-compatible embedding API
            @wrap_embedding_func_with_attrs(
                embedding_dim=embedding_dim, max_token_size=8191, model_name=model
            )
            async def embedding_func(texts, **kwargs):
                return await openai_embedding(
                    texts=texts,
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    dimensions=_truncate_dim,
                    **kwargs,
                )

            return embedding_func
        elif provider == "mimo":
            # MiMo uses OpenAI-compatible embedding API
            @wrap_embedding_func_with_attrs(
                embedding_dim=embedding_dim, max_token_size=8191, model_name=model
            )
            async def embedding_func(texts, **kwargs):
                return await openai_embedding(
                    texts=texts,
                    model=model,
                    api_key=api_key,
                    base_url=base_url,
                    extra_body={"thinking": {"type": "disabled"}},
                    dimensions=_truncate_dim,
                    **kwargs,
                )

            return embedding_func
        else:
            # Fallback to default Azure embedding
            return openai_embedding

    # Determine which API key to use based on provider
    # Use overrides if provided, otherwise use settings
    provider = (llm_override and llm_override.get("provider")) or settings.provider
    if not provider:
        raise ValueError("No LLM provider configured. Set a provider in Settings.")

    # Handle 'default' provider from frontend
    if provider == "default":
        provider = settings.provider
        if not provider:
            raise ValueError("No LLM provider configured. Set a provider in Settings.")

    folder_emb_provider = folder.embedding_provider if folder else None
    folder_emb_model = folder.embedding_model if folder else None

    # Use settings.provider as fallback for embedding_provider instead of the resolved provider (which might be overridden)
    # This ensures that if the user selects a custom LLM for extraction, embeddings still use the system default.
    embedding_provider = (
        (embedding_override and embedding_override.get("provider"))
        or folder_emb_provider
        or settings.embedding_provider
        or settings.provider
    )
    if not embedding_provider:
        raise ValueError("No embedding provider configured. Set a provider in Settings.")

    logger.info(
        f"DEBUG: Resolved Providers - LLM: {provider}, Embedding: {embedding_provider} (Folder Emb: {folder_emb_provider})"
    )
    logger.info(
        f"DEBUG: Settings - Provider: {settings.provider}, EmbProvider: {settings.embedding_provider}"
    )

    model = (llm_override and llm_override.get("model")) or settings.model
    if not model:
        raise ValueError("No LLM model configured. Set a model in Settings.")

    logger.info(f"DEBUG: get_user_rag_instance - Final Provider: {provider}, Final Model: {model}")
    if llm_override:
        logger.info(f"DEBUG: llm_override was present: {llm_override}")
    else:
        logger.info("DEBUG: llm_override was None")

    # If the selected model is 'custom' or 'custom-model' (from UI dropdown),
    # use the actual model name from settings (custom_api_model)
    if provider == "custom" and (model == "custom" or model == "custom-model"):
        if not settings.custom_api_model:
            raise ValueError(
                "Custom provider selected but no model configured. Set custom_api_model in Settings."
            )
        model = settings.custom_api_model

    embedding_model = (
        (embedding_override and embedding_override.get("model"))
        or folder_emb_model
        or settings.embedding_model
    )
    if not embedding_model:
        raise ValueError("No embedding model configured. Set an embedding model in Settings.")

    logger.info(
        f"DEBUG: Resolved Embedding - Model: {embedding_model}, Provider: {embedding_provider} "
        f"(Override: {embedding_override}, FolderModel: {folder_emb_model}, SettingsModel: {settings.embedding_model})"
    )

    # Get API keys for LLM provider
    llm_api_key = None
    llm_base_url = None
    llm_api_version = None
    valid_gemini_oauth_token = None

    if (provider == "gemini" or embedding_provider == "gemini") and getattr(
        settings, "gemini_oauth_token", None
    ):
        from pathyderm.api.auth.gemini_auth import ensure_valid_gemini_oauth_token

        valid_gemini_oauth_token = ensure_valid_gemini_oauth_token(db, settings)

    if provider == "openai":
        llm_api_key = settings.openai_api_key
    elif provider == "openai_oauth":
        if getattr(settings, "openai_access_token", None):
            llm_api_key = (
                f"oauth:{settings.openai_access_token}:{getattr(settings, 'openai_account_id', '')}"
            )
        else:
            llm_api_key = getattr(settings, "openai_api_key", None)
    elif provider == "deepseek":
        llm_api_key = settings.deepseek_api_key
    elif provider == "gemini":
        if valid_gemini_oauth_token:
            llm_api_key = f"oauth:{valid_gemini_oauth_token}"
        else:
            llm_api_key = getattr(settings, "gemini_api_key", None)
    elif provider == "google_oauth":
        if getattr(settings, "google_access_token", None):
            llm_api_key = f"oauth:{settings.google_access_token}"
        else:
            llm_api_key = getattr(settings, "gemini_api_key", None)
    elif provider == "openrouter":
        llm_api_key = settings.openrouter_api_key
        llm_base_url = "https://openrouter.ai/api/v1"
    elif provider == "custom":
        llm_api_key = settings.custom_api_key
        llm_base_url = settings.custom_api_base_url
        # Guard: custom provider requires explicit base_url. Without this OpenAI
        # client falls into default api.openai.com and tries to authenticate with key
        # custom (usually placeholder), resulting in APIConnectionError
        # or 401 after retry loop — difficult to diagnose in logs.
        if not llm_base_url:
            from fastapi import HTTPException

            raise HTTPException(
                status_code=400,
                detail=(
                    "Provider 'custom' selecionado mas `custom_api_base_url` está vazio. "
                    "Configure o endpoint OpenAI-compatible em Settings → Advanced, "
                    "ou escolha outro provider (openrouter, openai, gemini, deepinfra, ...). "
                    "Sem base_url, as chamadas caem em api.openai.com e falham silenciosamente."
                ),
            )
    elif provider == "mimo":
        llm_api_key = settings.mimo_api_key
    elif provider == "deepinfra":
        llm_api_key = settings.deepinfra_api_key
        llm_base_url = "https://api.deepinfra.com/v1/openai"

    # Get API keys for Embedding provider
    emb_api_key = None
    emb_base_url = None
    emb_api_version = None

    if embedding_provider == "openai":
        emb_api_key = settings.openai_api_key
    elif embedding_provider == "openai_oauth":
        if getattr(settings, "openai_access_token", None):
            emb_api_key = (
                f"oauth:{settings.openai_access_token}:{getattr(settings, 'openai_account_id', '')}"
            )
        else:
            emb_api_key = getattr(settings, "openai_api_key", None)
    elif embedding_provider == "jina":
        emb_api_key = getattr(settings, "jina_api_key", None)
    elif embedding_provider == "deepseek":
        emb_api_key = settings.deepseek_api_key
    elif embedding_provider == "gemini":
        if valid_gemini_oauth_token:
            emb_api_key = f"oauth:{valid_gemini_oauth_token}"
        else:
            emb_api_key = getattr(settings, "gemini_api_key", None)
    elif embedding_provider == "google_oauth":
        if getattr(settings, "google_access_token", None):
            emb_api_key = f"oauth:{settings.google_access_token}"
        else:
            emb_api_key = getattr(settings, "gemini_api_key", None)
    elif embedding_provider == "openrouter":
        emb_api_key = settings.openrouter_api_key
    elif embedding_provider == "custom":
        emb_api_key = settings.custom_api_key
        emb_base_url = settings.custom_api_base_url
        # Same LLM custom guard — see comment above.
        if not emb_base_url:
            from fastapi import HTTPException

            raise HTTPException(
                status_code=400,
                detail=(
                    "Embedding provider 'custom' selecionado mas `custom_api_base_url` está vazio. "
                    "Configure o endpoint em Settings → Advanced ou escolha outro embedding provider."
                ),
            )
    elif embedding_provider == "deepinfra":
        emb_api_key = settings.deepinfra_api_key

    # DEBUG LOGGING
    masked_llm_key = (
        f"{llm_api_key[:4]}...{llm_api_key[-4:]}"
        if llm_api_key and len(llm_api_key) > 8
        else "None"
    )
    masked_emb_key = (
        f"{emb_api_key[:4]}...{emb_api_key[-4:]}"
        if emb_api_key and len(emb_api_key) > 8
        else "None"
    )
    logger.info(
        f"DEBUG: User {user_id} Settings - Provider: {provider}, LLM Key: {masked_llm_key}, Emb Provider: {embedding_provider}, Emb Key: {masked_emb_key}"
    )

    if provider == "openai":
        key_val = llm_api_key
        masked = f"{key_val[:4]}..." if key_val else "None"
        logger.info(f"DEBUG: OpenAI Key in Settings: {masked} if present else None")

    # Create LLM and embedding functions with user's keys
    # Note: We do NOT fall back to default instance if keys are missing here.
    # Instead, we let create_llm_func/create_embedding_func handle it (they might use env vars or raise specific errors).

    if model == "None":
        logger.info(f"Using Null LLM for user {user_id} (Skipping extraction)")
        llm_func = create_null_llm_func()
    else:
        llm_func = create_llm_func(provider, model, llm_api_key, llm_base_url, llm_api_version)

    embedding_func = create_embedding_func(
        embedding_provider, embedding_model, emb_api_key, emb_base_url, emb_api_version
    )

    # Inject native metadata to enable AuditLogger
    target_folder_id = folder.id if folder else None

    def inject_folder_kwargs(original_func):
        async def wrapped(*args, **kwargs):
            if target_folder_id is not None:
                kwargs["folder_id"] = target_folder_id
                kwargs["folder_id_for_audit"] = target_folder_id
            return await original_func(*args, **kwargs)

        if hasattr(original_func, "embedding_dim"):
            wrapped.embedding_dim = original_func.embedding_dim
            wrapped.max_token_size = getattr(original_func, "max_token_size", 8191)
            wrapped.model_name = getattr(original_func, "model_name", "")
        return wrapped

    if target_folder_id is not None:
        llm_func = inject_folder_kwargs(llm_func)
        embedding_func = inject_folder_kwargs(embedding_func)

    # Create PathRAG instance with user's configuration
    try:
        logger.info(
            f"Creating PathRAG instance for user {user_id} with LLM provider {provider} and Embedding provider {embedding_provider}"
        )
        addon_params = {}
        if entity_types_override:
            addon_params["entity_types"] = entity_types_override
        elif settings.entity_types:
            addon_params["entity_types"] = _parse_entity_types(settings.entity_types)
        if settings.extraction_instructions:
            addon_params["extraction_instructions"] = settings.extraction_instructions

        addon_params["keyword_extraction_model"] = settings.keyword_extraction_model
        addon_params["worker_agent_model"] = settings.worker_agent_model
        addon_params["agent_max_iterations"] = getattr(settings, "agent_max_iterations", 0) or 0
        addon_params["enable_reasoning_main"] = (
            getattr(settings, "enable_reasoning_main", False) or False
        )
        addon_params["enable_reasoning_worker"] = (
            getattr(settings, "enable_reasoning_worker", False) or False
        )
        addon_params["enable_reasoning_keyword"] = (
            getattr(settings, "enable_reasoning_keyword", False) or False
        )
        addon_params["show_reasoning_main"] = getattr(settings, "show_reasoning_main", True)
        addon_params["secondary_chat_model"] = settings.secondary_chat_model
        addon_params["secondary_prompt_model"] = settings.secondary_prompt_model

        # --- [Arquitetura 2] Fact-Triples: resolve setting (folder > user) ---
        # Default off. Admin calls user_settings or override by folder.
        if fact_triples_override in ("on", "off"):
            addon_params["fact_triples_enabled"] = fact_triples_override == "on"
        else:
            try:
                from pathyderm.ingestion.fact_triples import resolve_fact_triples_enabled

                addon_params["fact_triples_enabled"] = resolve_fact_triples_enabled(
                    settings, folder
                )
            except Exception as _ft_err:
                logger.debug(f"[FactTriples] resolve failed: {_ft_err}")
                addon_params["fact_triples_enabled"] = False

        # --- RAG/PathRAG ingestion flags ---
        addon_params["rag_enabled"] = rag_enabled
        addon_params["pathrag_enabled"] = pathrag_enabled

        # --- Focused QA Engine ---
        # Default path of factual QA (rerank + fusion + diversity + prompt
        # Default ON; only off via use_focused_qa=explicit false.
        _advanced_config = settings.advanced_config or {}
        _compression_model_ref = str(
            _advanced_config.get("llm_context_compression_model") or ""
        ).strip()
        _compression_endpoint = str(
            _advanced_config.get("llm_context_compression_endpoint") or ""
        ).strip()
        if _compression_model_ref and not _compression_endpoint:
            _compression_provider, _compression_model = (
                _compression_model_ref.split(":", 1)
                if ":" in _compression_model_ref
                else ("", _compression_model_ref)
            )
            if _compression_provider == "custom" and _compression_model:
                _profiles = []
                if isinstance(_advanced_config, dict):
                    _profiles = _advanced_config.get("custom_model_profiles") or []
                for _profile in _profiles:
                    if (
                        isinstance(_profile, dict)
                        and str(_profile.get("model") or "").strip() == _compression_model
                    ):
                        _compression_endpoint = str(_profile.get("base_url") or "").strip()
                        break
                if not _compression_endpoint and settings.custom_openrouter_models:
                    try:
                        _custom_models = json.loads(settings.custom_openrouter_models)
                    except json.JSONDecodeError:
                        _custom_models = []
                    for _model in _custom_models:
                        if (
                            isinstance(_model, dict)
                            and _model.get("provider") == "custom"
                            and str(_model.get("id") or "").strip() == _compression_model
                        ):
                            _compression_endpoint = str(_model.get("base_url") or "").strip()
                            break

        addon_params["llm_context_compression_enabled"] = bool(
            _advanced_config.get("llm_context_compression_enabled", False)
        )
        addon_params["llm_context_compression_model"] = _compression_model_ref
        addon_params["llm_context_compression_endpoint"] = str(_compression_endpoint or "").strip()
        try:
            _compression_ratio = float(_advanced_config.get("llm_context_compression_ratio", 0.5))
        except (TypeError, ValueError):
            _compression_ratio = 0.5
        addon_params["llm_context_compression_ratio"] = max(
            0.05,
            min(1.0, _compression_ratio),
        )
        _explicit_focused = _advanced_config.get("use_focused_qa")
        _use_focused_qa = bool(_explicit_focused) if _explicit_focused is not None else True
        addon_params["use_focused_qa"] = _use_focused_qa

        # extractive_mode: True = prompt FACTOID curto (1-3 frases, 1 tag no fim),
        # house with template of benchmark/teste. False = prompt RICH (multi-quotation
        # Inline, proportional size), chat behavior. Default False.
        # Test harness override via in-memory advanced_config["extractive_mode"]=True.
        addon_params["extractive_mode"] = bool(_advanced_config.get("extractive_mode", False))

        # Settings-drive with auto-resolve for missing K's.
        #   - default_chat_chunks: Light recovery roof (K base)
        #   - rerank_pool_k: pool de rerank
        #   - final_context_k: top-N final to LLM
        #   - max_chars_per_chunk: clamp por chunk
        _k_base_raw = getattr(settings, "default_chat_chunks", None) or 20
        _pool_raw = _advanced_config.get("rerank_pool_k")
        _topn_raw = _advanced_config.get("final_context_k")
        _max_chars_raw = _advanced_config.get("max_chars_per_chunk")

        _k_base = int(_k_base_raw)
        if _k_base < 1:
            raise ValueError(f"default_chat_chunks deve ser >= 1. Recebido: {_k_base}.")
        # Auto-resolve when absent: pool=k_base, top_n=min(8, pool_k).
        # Cap per pool_k (not by k_base) avoids configs where user set pool
        # low but top_n auto would stay up → ValueError in the validator.
        _pool_k = int(_pool_raw) if _pool_raw is not None else _k_base
        _top_n = int(_topn_raw) if _topn_raw is not None else min(8, _pool_k)

        if _pool_k < 1 or _top_n < 1:
            raise ValueError(f"K's devem ser >= 1. Recebido: pool={_pool_k}, top_n={_top_n}.")
        if _pool_k > _k_base:
            # Pool larger than k_base is valid: retrieval_multiplier (6x)
            # It generates hundreds of candidates to maximize recall
            # the SaliencyFilter cap before the rerank, not later.
            logger.warning(
                f"rerank_pool_k ({_pool_k}) > default_chat_chunks ({_k_base}). "
                "Pool de rerank maior que k_base — o retrieval_multiplier compensará."
            )
        if _top_n > _pool_k:
            raise ValueError(
                f"final_context_k ({_top_n}) > rerank_pool_k ({_pool_k}). "
                "Top-N final não pode superar o pool rerankeado. Ajuste no UI."
            )
        addon_params["rerank_pool_k"] = _pool_k
        addon_params["final_context_k"] = _top_n

        if _max_chars_raw is not None:
            try:
                _max_chars = int(_max_chars_raw)
                if _max_chars >= 100:
                    addon_params["max_chars_per_chunk"] = _max_chars
            except (TypeError, ValueError):
                pass

        _resolved_from = []
        if _pool_raw is None:
            _resolved_from.append(f"pool={_pool_k} (auto)")
        if _topn_raw is None:
            _resolved_from.append(f"top_n={_top_n} (auto)")
        _resolution_note = (
            f" — auto-resolved: {', '.join(_resolved_from)}" if _resolved_from else ""
        )
        logger.info(
            f"[RAG.config] k_base={_k_base}, "
            f"rerank_pool={_pool_k}, top_n={_top_n}{_resolution_note}"
        )
        # Allow focused QA to use Qwen3-Reranker through DeepInfra.
        addon_params["deepinfra_api_key"] = settings.deepinfra_api_key or ""
        # LLM temperature extractive (main response). 0.0 = deterministic
        # (helps make benchmarks reproducible). Read advanced_config.eval_temperature.
        try:
            _eval_temp_raw = _advanced_config.get("eval_temperature")
            _eval_temp = float(_eval_temp_raw) if _eval_temp_raw is not None else 0.0
        except (TypeError, ValueError):
            _eval_temp = 0.0
        addon_params["eval_temperature"] = max(0.0, min(2.0, _eval_temp))
        # For focused_qa with local server (provider=custom): displays URL
        # and model name pro engine make direct non-stream calls, bypassing
        # o wrapper de streaming (que perde thinking content em llama.cpp).
        # CRITICAL: Only activates local_url when:
        #   1. default_chat_model also points to custom (global case), E
        #   2. NO `llm_override` pointing to another provider (per-chat case).
        # Bug 1 (already fixed): default_chat_model=openrouter:* +provider=customer
        #   He always used local Qwen instead of the chosen model.
        # Bug 2 (corrected here): user chooses DeepSeek/OpenRouter/etc in the tool tab
        #   chat (llm_override), but as settings.provider=global cost, the
        #   local_url was set and the engine called the site instead of API
        #   Now override per-chat takes priority.
        _override_provider = ((llm_override or {}).get("provider") or "").lower()
        _override_model = ((llm_override or {}).get("model") or "").lower()
        _provider_lower = (settings.provider or "").lower()
        _default_model = (settings.default_chat_model or "").lower()
        # Effective provider: override per-chat takes precedence over settings.
        _effective_provider = _override_provider or _provider_lower
        _effective_model = _override_model or _default_model
        _wants_local = _effective_provider == "custom" and (
            _effective_model.startswith("custom") or _effective_model == ""
        )
        if _wants_local:
            addon_params["small_model_local_url"] = settings.custom_api_base_url or ""
            addon_params["small_model_local_model"] = settings.custom_api_model or ""
            addon_params["small_model_local_api_key"] = settings.custom_api_key or ""
        else:
            # When an override selects a remote provider (e.g., DeepSeek or OpenRouter), ensure
            # that the engine does NOT use local_url inherited from previous runs.
            addon_params["small_model_local_url"] = ""
            addon_params["small_model_local_model"] = ""
            addon_params["small_model_local_api_key"] = ""

        # --- Reranker UNIFICADO ---
        # Settings-driven with 1 single field `advanced_config.reranker_model`.
        # The catalog (reranker_catalog.CROSS_ENCODER_MODELS) knows if each model is
        # `kind="local"` (HF transformers) ou `kind="api"` (DeepInfra/etc).
        # Backend holds the 2 fields (api_reranker_*, cross_encoder_model) by
        # compat — the solution below POPULA ONLY ONE, based on the kind of model
        # chosen. The other is zeroed.
        #
        # Backward compat: If reranker_model is NOT set, read the fields
        # legacy (cross_encoder_model + api_reranker_enabled/model) as before.
        try:
            from pathyderm.retrieval.reranker_catalog import get_reranker_info
            from pathyderm.retrieval.reranker_settings import (
                resolve_api_reranker_enabled,
                resolve_api_reranker_model,
                resolve_cross_encoder_model,
                resolve_rerank_entity_seeds,
                resolve_rerank_fact_triples,
            )

            _adv = settings.advanced_config or {}
            _unified_model = _adv.get("reranker_model")

            # Master toggle: advanced_config.reranker_enabled (default True).
            # When False, push all 3 routes (chunks/entity/fact) off
            # and ignores the configured model.
            _reranker_master_raw = _adv.get("reranker_enabled")
            _reranker_master = (
                bool(_reranker_master_raw) if _reranker_master_raw is not None else True
            )

            if not _reranker_master:
                # Master OFF: pula reranking whole
                addon_params["rerank_chunks_enabled"] = False
                addon_params["rerank_entity_seeds"] = False
                addon_params["rerank_fact_triples"] = False
            else:
                # Master ON: respects individual toggles.
                # rerank_chunks default=True (main rerank is default path).
                # entity_seeds e fact_triples default=False (opt-in extras).
                _rerank_chunks_raw = _adv.get("rerank_chunks")
                addon_params["rerank_chunks_enabled"] = (
                    bool(_rerank_chunks_raw) if _rerank_chunks_raw is not None else True
                )
                addon_params["rerank_entity_seeds"] = resolve_rerank_entity_seeds(settings)
                addon_params["rerank_fact_triples"] = resolve_rerank_fact_triples(settings)

            if _unified_model:
                # 1 unified model for ALL 3 rerank routes:
                # - chunks (focused_qa_engine: usa api_reranker_* OU cross_encoder_model)
                # - entity_seeds (local_search consulta cross_encoder_model + rerank_entity_seeds)
                # - fact_triples (context_builder/search_tools consultam cross_encoder_model + rerank_fact_triples)
                # Everything points to the same model. Each route has its own toggle.
                _is_custom_profile = str(_unified_model).startswith("custom:")
                _info = get_reranker_info(_unified_model)
                if _info:
                    _kind = _info.kind
                elif _is_custom_profile or "/" not in str(_unified_model):
                    # Custom IDs (`custom:<id>`) or without `/` are not repos HF Hub.
                    _kind = "api"
                else:
                    _kind = "local"
                # Chunk toggle: if off, force api_reranker_enabled=False
                # and zera api_reranker_model (focused_qa_engine respects that).
                # cross_encoder_model is still set (extras can use).
                if not addon_params["rerank_chunks_enabled"] or _kind == "local":
                    addon_params["api_reranker_enabled"] = False
                    addon_params["api_reranker_model"] = ""
                else:
                    addon_params["api_reranker_enabled"] = True
                    addon_params["api_reranker_model"] = _unified_model
                    if _is_custom_profile or (_info and _info.provider == "custom"):
                        _profiles = _adv.get("custom_model_profiles") or []
                        _custom_profile_id = (
                            str(_unified_model).split(":", 1)[1]
                            if _is_custom_profile and ":" in str(_unified_model)
                            else "default"
                        )
                        _reranker_profile = next(
                            (
                                p
                                for p in _profiles
                                if isinstance(p, dict) and str(p.get("id")) == _custom_profile_id
                            ),
                            {},
                        )
                        if not _reranker_profile and _profiles and isinstance(_profiles[0], dict):
                            _reranker_profile = _profiles[0]
                        _custom_model = str(_reranker_profile.get("model") or "").strip()
                        _custom_base_url = str(_reranker_profile.get("base_url") or "").strip()
                        if not _custom_base_url or not _custom_model:
                            raise ValueError(
                                "Reranker custom selecionado, mas o perfil escolhido em "
                                "Custom Protocol não tem Base URL e Model Name configurados."
                            )
                        addon_params["api_reranker_model"] = _custom_model
                        addon_params["api_reranker_base_url"] = _custom_base_url
                        addon_params["api_reranker_api_key"] = str(
                            _reranker_profile.get("api_key") or ""
                        )
                # cross_encoder_model ALWAYS = reranker_model (extra routes use).
                addon_params["cross_encoder_model"] = _unified_model
                logger.info(
                    f"[Reranker.unified] model={_unified_model} kind={_kind} "
                    f"(toggles: chunks={addon_params['rerank_chunks_enabled']}, "
                    f"entities={addon_params['rerank_entity_seeds']}, "
                    f"triples={addon_params['rerank_fact_triples']})"
                )
            else:
                # LEGISLATED WAY: Reads the 3 ancient fields.
                addon_params["cross_encoder_model"] = resolve_cross_encoder_model(settings)
                addon_params["api_reranker_enabled"] = resolve_api_reranker_enabled(settings)
                addon_params["api_reranker_model"] = resolve_api_reranker_model(settings)
                logger.info(
                    f"[Reranker.legacy] cross_encoder={addon_params['cross_encoder_model']} "
                    f"api_enabled={addon_params['api_reranker_enabled']} "
                    f"api_model={addon_params['api_reranker_model']}"
                )
        except Exception as _ce_err:
            logger.debug(f"[Reranker] resolve failed: {_ce_err}")
            addon_params["cross_encoder_model"] = None
            addon_params["rerank_entity_seeds"] = False
            addon_params["rerank_fact_triples"] = False
            addon_params["api_reranker_enabled"] = True
            addon_params["api_reranker_model"] = "Qwen/Qwen3-Reranker-4B"

        try:
            # LLMLingua Injection
            _adv = settings.advanced_config or {}
            _custom_profiles = _adv.get("custom_model_profiles", [])
            _active_profile_id = _adv.get("active_custom_profile_id")
            _target_profile = None
            if _active_profile_id:
                _target_profile = next(
                    (p for p in _custom_profiles if p.get("id") == _active_profile_id), None
                )
            if not _target_profile and _custom_profiles:
                _target_profile = _custom_profiles[0]

            if _target_profile:
                addon_params["llmlingua_enabled"] = _target_profile.get("llmlingua_enabled", False)
                addon_params["llmlingua_endpoint"] = _target_profile.get(
                    "llmlingua_endpoint", "http://100.77.58.23:8082/compress"
                )
                addon_params["llmlingua_ratio"] = _target_profile.get("llmlingua_ratio", 0.5)
        except Exception as _llm_err:
            logger.debug(f"[LLMLingua] Failed to parse custom profile config: {_llm_err}")

        addon_params["keyword_extraction_api_keys"] = {
            "openai": settings.openai_api_key,
            "openai_oauth": (
                f"oauth:{settings.openai_access_token}:{getattr(settings, 'openai_account_id', '')}"
                if getattr(settings, "openai_access_token", None)
                else settings.openai_api_key
            ),
            "deepseek": settings.deepseek_api_key,
            "gemini": (
                f"oauth:{valid_gemini_oauth_token}"
                if valid_gemini_oauth_token
                else getattr(settings, "gemini_api_key", None)
            ),
            "google_oauth": (
                f"oauth:{settings.google_access_token}"
                if getattr(settings, "google_access_token", None)
                else getattr(settings, "gemini_api_key", None)
            ),
            "openrouter": settings.openrouter_api_key,
            "deepinfra": settings.deepinfra_api_key,
            "mimo": settings.mimo_api_key,
            "custom": settings.custom_api_key,
            "moonshot": getattr(settings, "moonshot_api_key", None),
            "anthropic": getattr(settings, "anthropic_api_key", None),
        }

        if namespace == "*":
            secure_namespace = f"user_{user_id}_*"
        elif namespace == "root":
            secure_namespace = f"user_{user_id}_root"
        else:
            secure_namespace = (
                f"user_{user_id}_folder_{folder.id}" if folder else f"user_{user_id}_root"
            )

        # Read chunk_min_token_size from advanced_config.
        # hidden: if absent, use the default class PathRAG (100)
        # user set a value in advanced_config.chunk_min_token_size, this
        # value is honored.
        _chunk_min = (settings.advanced_config or {}).get("chunk_min_token_size")
        try:
            _chunk_min = int(_chunk_min) if _chunk_min is not None else None
        except (TypeError, ValueError):
            _chunk_min = None

        _pathrag_kwargs = dict(
            working_dir=WORKING_DIR,
            llm_model_func=llm_func,
            embedding_func=embedding_func,
            llm_model_name=model,
            chunk_token_size=settings.chunk_token_size or 600,
            chunk_overlap_token_size=settings.chunk_overlap_token_size or 80,
        )
        try:
            from pathyderm.generation.focused_qa_engine import set_rerank_concurrency

            _rerank_cap = getattr(settings, "concurrent_requests_rerank", None)
            set_rerank_concurrency(_rerank_cap if _rerank_cap is not None else 4)
        except Exception:
            pass
        user_rag = PathRAG(
            **_pathrag_kwargs,
            llm_model_max_async=settings.concurrent_requests_llm
            if settings.concurrent_requests_llm is not None
            else 8,
            llm_limiter_name=f"llm_user_{user_id}",
            embedding_func_max_async=settings.concurrent_requests_embedding
            if settings.concurrent_requests_embedding is not None
            else 24,
            llm_model_kwargs={
                "api_key": llm_api_key,
                "base_url": llm_base_url,
                "model": model,
                "provider": provider,
            },
            kv_storage="PostgresKVStorage",
            vector_storage="PostgresVectorDBStorage",
            graph_storage="PostgresGraphStorage",
            addon_params=addon_params,
            kb_namespace=secure_namespace,
        )
        return user_rag
    except Exception as e:
        logger.error(f"Error creating PathRAG instance for user {user_id}: {e}")
        logger.exception("Full traceback:")
        raise


def reload_rag_instance():
    """
    Reload the PathRAG instance to recognize new data files.
    """
    global _rag_instance

    logger.info("Reloading PathRAG instance...")

    # Create a new instance
    _rag_instance = PathRAG(
        working_dir=WORKING_DIR,
        llm_model_func=openai_complete,
        kv_storage="PostgresKVStorage",
        vector_storage="PostgresVectorDBStorage",
        graph_storage="PostgresGraphStorage",
    )

    logger.info("PathRAG instance reloaded successfully")
    return _rag_instance

import os

from openai import APIConnectionError, AsyncOpenAI, BadRequestError, RateLimitError, Timeout
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from pathyderm.lib.utils import locate_json_string_body_from_string


@retry(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=60),
    retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout)),
)
async def openrouter_complete_if_cache(
    model,
    prompt,
    system_prompt=None,
    history_messages=None,
    api_key=None,
    **kwargs,
):
    openai_async_client = AsyncOpenAI(
        api_key=api_key or os.getenv("OPENROUTER_API_KEY"),
        base_url="https://openrouter.ai/api/v1",
    )
    kwargs.pop("hashing_kv", None)
    kwargs.pop("keyword_extraction", None)
    kwargs.pop("provider", None)
    v1 = kwargs.pop("folder_id", None)
    v2 = kwargs.pop("folder_id_for_audit", None)
    audit_folder_id = v1 or v2
    v3 = kwargs.pop("thread_uuid", None)
    v4 = kwargs.pop("thread_uuid_for_audit", None)
    audit_thread_uuid = v3 or v4
    kwargs.pop("agent_mode", None)
    kwargs.pop("namespace", None)
    kwargs.pop("top_k", None)

    # Reasoning 2-way toggle using centralized classification
    enable_reasoning = kwargs.pop("enable_reasoning", False)
    from pathyderm.llm.model_registry import ModelRegistry

    _model_id = kwargs.get("model", "") or ""
    _r_type = ModelRegistry.classify_reasoning(_model_id, "openrouter")
    if _r_type == "hybrid":
        if enable_reasoning:
            existing_extra = kwargs.pop("extra_body", {}) or {}
            existing_extra["reasoning"] = {"enabled": True, "effort": "medium"}
            kwargs["extra_body"] = existing_extra
    elif _r_type == "native":
        kwargs.pop("temperature", None)
        kwargs.pop("top_p", None)

    messages = []
    if system_prompt:
        sp_clean = system_prompt.replace("\x00", "")
        messages.append({"role": "system", "content": sp_clean})
    for m in history_messages or []:
        m_clean = m.copy()
        if "content" in m_clean and isinstance(m_clean["content"], str):
            m_clean["content"] = m_clean["content"].replace("\x00", "")
        messages.append(m_clean)
    if prompt is not None:
        p_clean = prompt.replace("\x00", "")
        messages.append({"role": "user", "content": p_clean})

    if (
        model
        and ("o1" in model.lower() or "o3" in model.lower() or "reason" in model.lower())
        and "max_tokens" in kwargs
    ):
        kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")

    extra_headers = {
        "HTTP-Referer": "https://pathrag.ai",
        "X-Title": "PathRAG",
    }

    try:
        response = await openai_async_client.chat.completions.create(
            model=model,
            messages=messages,
            extra_headers=extra_headers,
            **kwargs,
        )
    except BadRequestError as e:
        if "max_tokens" in str(e) and "max_completion_tokens" in str(e) and "max_tokens" in kwargs:
            kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
            response = await openai_async_client.chat.completions.create(
                model=model,
                messages=messages,
                extra_headers=extra_headers,
                **kwargs,
            )
        else:
            raise e

    usage = getattr(response, "usage", None)
    if usage:
        import asyncio

        from .audit_logger import log_token_usage_async

        prompt_t = getattr(usage, "prompt_tokens", 0)
        completion_t = getattr(usage, "completion_tokens", 0)
        total_t = getattr(usage, "total_tokens", 0)

        completion_details = getattr(usage, "completion_tokens_details", None)
        reasoning_t = (
            getattr(completion_details, "reasoning_tokens", 0) if completion_details else 0
        )

        asyncio.create_task(  # noqa: RUF006 - fire-and-forget background task
            log_token_usage_async(
                model=model,
                prompt_tokens=prompt_t,
                completion_tokens=completion_t,
                reasoning_tokens=reasoning_t,
                total_tokens=total_t,
                folder_id=audit_folder_id,
                thread_uuid=audit_thread_uuid,
            )
        )

    if response is None:
        raise RuntimeError(
            f"OpenRouter returned None response (model={model}). "
            "Likely upstream timeout or provider error."
        )
    if not getattr(response, "choices", None):
        raise RuntimeError(
            f"OpenRouter returned empty/None choices (model={model}). "
            "Likely safety filter, content moderation block, or provider error."
        )
    choice = response.choices[0]
    if choice is None or getattr(choice, "message", None) is None:
        raise RuntimeError(f"OpenRouter returned malformed choice (model={model}).")
    return choice.message.content or ""


async def openrouter_complete(
    prompt,
    system_prompt=None,
    history_messages=None,
    keyword_extraction=False,
    **kwargs,
) -> str:
    model = kwargs.pop("model", "openai/gpt-4o")
    result = await openrouter_complete_if_cache(
        model,
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages,
        **kwargs,
    )
    if keyword_extraction:
        return locate_json_string_body_from_string(result)
    return result

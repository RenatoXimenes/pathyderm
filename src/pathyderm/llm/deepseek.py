import os

from openai import APIConnectionError, AsyncOpenAI, RateLimitError, Timeout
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
async def deepseek_complete_if_cache(
    model,
    prompt,
    system_prompt=None,
    history_messages=None,
    api_key=None,
    **kwargs,
):
    openai_async_client = AsyncOpenAI(
        api_key=api_key or os.getenv("DEEPSEEK_API_KEY"),
        base_url="https://api.deepseek.com",
    )
    kwargs.pop("hashing_kv", None)
    kwargs.pop("keyword_extraction", None)
    kwargs.pop("provider", None)
    kwargs.pop("model", None)
    v1 = kwargs.pop("folder_id", None)
    v2 = kwargs.pop("folder_id_for_audit", None)
    audit_folder_id = v1 or v2
    v3 = kwargs.pop("thread_uuid", None)
    v4 = kwargs.pop("thread_uuid_for_audit", None)
    audit_thread_uuid = v3 or v4
    kwargs.pop("agent_mode", None)
    kwargs.pop("namespace", None)
    kwargs.pop("top_k", None)
    kwargs.pop("enable_reasoning", None)

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(history_messages or [])
    if prompt is not None:
        messages.append({"role": "user", "content": prompt})

    response = await openai_async_client.chat.completions.create(
        model=model, messages=messages, **kwargs
    )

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
            f"DeepSeek returned None response (model={model}). "
            "Likely upstream timeout or provider error."
        )
    if not getattr(response, "choices", None):
        raise RuntimeError(
            f"DeepSeek returned empty/None choices (model={model}). "
            "Likely safety filter, content moderation block, or provider error."
        )
    _choice = response.choices[0]
    if _choice is None or getattr(_choice, "message", None) is None:
        raise RuntimeError(f"DeepSeek returned malformed choice (model={model}).")
    return _choice.message.content or ""


async def deepseek_complete(
    prompt,
    system_prompt=None,
    history_messages=None,
    keyword_extraction=False,
    **kwargs,
) -> str:
    model = kwargs.pop("model", "deepseek-chat")
    result = await deepseek_complete_if_cache(
        model,
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages,
        **kwargs,
    )
    if keyword_extraction:
        return locate_json_string_body_from_string(result)
    return result


async def deepseek_complete_if_cache_stream(
    model,
    prompt,
    system_prompt=None,
    history_messages=None,
    api_key=None,
    base_url=None,
    **kwargs,
):
    openai_async_client = AsyncOpenAI(
        api_key=api_key or os.getenv("DEEPSEEK_API_KEY"),
        base_url=base_url or "https://api.deepseek.com",
    )
    kwargs.pop("hashing_kv", None)
    kwargs.pop("keyword_extraction", None)
    kwargs.pop("provider", None)
    kwargs.pop("model", None)
    folder_id = kwargs.pop("folder_id", None)
    thread_uuid = kwargs.pop("thread_uuid", None)
    kwargs.pop("agent_mode", None)
    kwargs.pop("namespace", None)
    kwargs.pop("top_k", None)
    kwargs.pop("enable_reasoning", None)

    messages = []
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
    messages.extend(history_messages or [])
    if prompt is not None:
        messages.append({"role": "user", "content": prompt})

    if not folder_id:
        folder_id = kwargs.get("folder_id_for_audit")
    if not thread_uuid:
        thread_uuid = kwargs.get("thread_uuid_for_audit")

    kwargs["stream"] = True
    stream_opts = kwargs.pop("stream_options", {})
    stream_opts["include_usage"] = True

    response_stream = await openai_async_client.chat.completions.create(
        model=model, messages=messages, stream_options=stream_opts, **kwargs
    )

    is_reasoning = False
    parsing_thinking_in_content = False
    content_buffer = ""

    async for response in response_stream:
        if response.choices:
            delta = response.choices[0].delta

            reasoning = getattr(delta, "reasoning_content", None)
            if not reasoning and hasattr(delta, "model_extra") and delta.model_extra:
                reasoning = delta.model_extra.get("reasoning")

            content = delta.content

            if reasoning:
                if not is_reasoning:
                    yield "<think>\n"
                    is_reasoning = True
                yield reasoning

            if content:
                if is_reasoning:
                    yield "\n</think>\n"
                    is_reasoning = False

                # Always buffer content and filter <think>...</think> inline.
                # Covers both native reasoning mirrors and local models (e.g. Qwen)
                # that emit <think> directly in content without reasoning_content.
                content_buffer += content
                while True:
                    if not parsing_thinking_in_content:
                        start_idx = content_buffer.find("<think>")
                        if start_idx != -1:
                            if start_idx > 0:
                                yield content_buffer[:start_idx]
                            content_buffer = content_buffer[start_idx + len("<think>") :]
                            parsing_thinking_in_content = True
                        else:
                            if len(content_buffer) > 10:
                                safe_chunk = content_buffer[:-7]
                                content_buffer = content_buffer[-7:]
                                if safe_chunk:
                                    yield safe_chunk
                            break
                    else:
                        end_idx = content_buffer.find("</think>")
                        if end_idx != -1:
                            content_buffer = content_buffer[end_idx + len("</think>") :]
                            parsing_thinking_in_content = False
                            if content_buffer.startswith("\n"):
                                content_buffer = content_buffer[1:]
                        else:
                            if len(content_buffer) > 10:
                                content_buffer = content_buffer[-8:]
                            break

        if hasattr(response, "usage") and response.usage:
            import asyncio

            from .audit_logger import log_token_usage_async

            prompt_t = getattr(response.usage, "prompt_tokens", 0)
            completion_t = getattr(response.usage, "completion_tokens", 0)
            total_t = getattr(response.usage, "total_tokens", 0)

            completion_details = getattr(response.usage, "completion_tokens_details", None)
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
                    folder_id=folder_id,
                    thread_uuid=thread_uuid,
                )
            )

    if is_reasoning:
        yield "\n</think>\n"

    if content_buffer and not parsing_thinking_in_content:
        yield content_buffer


async def deepseek_complete_stream(
    prompt,
    system_prompt=None,
    history_messages=None,
    keyword_extraction=False,
    **kwargs,
):
    model = kwargs.pop("model", "deepseek-chat")
    async for token in deepseek_complete_if_cache_stream(
        model,
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages,
        **kwargs,
    ):
        yield token

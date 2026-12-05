import asyncio
import json
import os

import numpy as np
from openai import APIConnectionError, AsyncOpenAI, BadRequestError, RateLimitError, Timeout
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
    wait_random_exponential,
)

from pathyderm.lib.utils import (
    locate_json_string_body_from_string,
    logger,
    wrap_embedding_func_with_attrs,
)

_client_cache = {}


def _get_openai_async_client(api_key: str, base_url: str, timeout: float) -> AsyncOpenAI:
    # Check if api_key represents an OAuth connection
    default_headers = {"originator": "pathyderm"}

    if api_key and api_key.startswith("oauth:"):
        parts = api_key.split(":")
        token = parts[1] if len(parts) > 1 else ""
        account_id = parts[2] if len(parts) > 2 else ""

        api_key = token

        # Preserve the original URL base if the token is from Google (ya29) or explicitly configured for Gemini/Google
        if not (token.startswith("ya29") or (base_url and "googleapis.com" in base_url)):
            # Map to Codex Endpoint (OpenAI only)
            base_url = "https://chatgpt.com/backend-api/codex"
            if account_id:
                default_headers["ChatGPT-Account-Id"] = account_id

    key = (api_key, base_url, timeout, json.dumps(default_headers, sort_keys=True))
    if key not in _client_cache:
        _client_cache[key] = AsyncOpenAI(
            api_key=api_key, base_url=base_url, timeout=timeout, default_headers=default_headers
        )
    return _client_cache[key]


@retry(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=60),
    retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout)),
)
async def openai_complete_if_cache(
    model,
    prompt,
    system_prompt=None,
    history_messages=None,
    base_url=None,
    api_key=None,
    **kwargs,
):
    api_key_val = api_key or os.getenv("OPENAI_API_KEY")
    base_url_val = base_url or os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")

    openai_async_client = _get_openai_async_client(
        api_key=api_key_val, base_url=base_url_val, timeout=300.0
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
    # Reasoning 2-way toggle: hybrid models get enabled/disabled, others stripped
    enable_reasoning = kwargs.pop("enable_reasoning", False)
    if base_url_val and ("openrouter" in base_url_val or "deepinfra" in base_url_val):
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

    # Handle reasoning models parameters
    if (
        model
        and ("o1" in model.lower() or "o3" in model.lower() or "reason" in model.lower())
        and "max_tokens" in kwargs
    ):
        kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")

    llmlingua_enabled = kwargs.pop("llmlingua_enabled", False)
    llmlingua_endpoint = kwargs.pop("llmlingua_endpoint", "http://100.77.58.23:8082/compress")
    llmlingua_ratio = kwargs.pop("llmlingua_ratio", 0.5)

    if llmlingua_enabled and prompt:
        import time

        import httpx

        start_time = time.time()
        try:
            from pathyderm.lib.utils import logger

            logger.info(
                f"LLMLingua: Compressing prompt via {llmlingua_endpoint} (ratio: {llmlingua_ratio})"
            )

            # Find the user message in messages array to replace it
            user_msg_idx = -1
            for i, m in enumerate(messages):
                if m.get("role") == "user":
                    user_msg_idx = i
                    break

            async with httpx.AsyncClient(timeout=120.0) as client:
                _resp = await client.post(
                    llmlingua_endpoint, json={"prompt": prompt, "rate": llmlingua_ratio}
                )
                if _resp.status_code == 200:
                    _data = _resp.json()
                    _compressed = _data.get("compressed_prompt") or _data.get("compressed_text")
                    if _compressed:
                        _orig_len = len(prompt)
                        _new_len = len(_compressed)
                        prompt = _compressed
                        if user_msg_idx != -1:
                            messages[user_msg_idx]["content"] = prompt

                        elapsed = time.time() - start_time
                        logger.info(
                            f"LLMLingua: Success! {_orig_len} -> {_new_len} chars in {elapsed:.2f}s."
                        )
                else:
                    logger.warning(f"LLMLingua returned status {_resp.status_code}: {_resp.text}")
        except Exception as e:
            logger.warning(
                f"LLMLingua compression failed ({e}). Proceeding with uncompressed prompt."
            )

    # Always stream and accumulate: when the asyncio task is cancelled mid-generation,
    # closing the HTTP connection signals the backend (llama-server) to stop immediately.
    # Non-streaming only detects client disconnect after the full response is sent — too late.
    kwargs.pop("stream", None)
    kwargs.pop("stream_options", None)

    async def _create_stream(**extra):
        return await openai_async_client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            stream_options={"include_usage": True},
            **extra,
        )

    try:
        stream = await _create_stream(**kwargs)
    except BadRequestError as e:
        if "max_tokens" in str(e) and "max_completion_tokens" in str(e) and "max_tokens" in kwargs:
            kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
            stream = await _create_stream(**kwargs)
        else:
            raise

    content_parts: list[str] = []
    usage = None
    async for chunk in stream:
        if chunk.choices and chunk.choices[0].delta and chunk.choices[0].delta.content:
            content_parts.append(chunk.choices[0].delta.content)
        if getattr(chunk, "usage", None):
            usage = chunk.usage

    if usage:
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

    if not content_parts:
        raise RuntimeError(
            f"OpenAI returned empty response (model={model}). "
            "Likely safety filter, content moderation block, or provider error."
        )

    result = "".join(content_parts)

    # Anti-Degenerative Loop Detection for Synchronous Results
    if len(result) > 1000:
        for size in [150, 250]:
            tail = result[-size:]
            if result.count(tail) >= 4:
                first_idx = result.find(tail)
                second_idx = result.find(tail, first_idx + len(tail))
                if second_idx != -1:
                    result = (
                        result[: second_idx + len(tail)]
                        + "\n\n[WARNING: The model entered a repetitive reasoning loop and was interrupted for safety.]"
                    )
                break

    # Sanitize <think>...</think> from non-streaming results.
    # Local models (e.g. Qwen) may wrap output in reasoning tags.
    if "<think>" in result:
        import re as _think_re

        result = _think_re.sub(r"<think>[\s\S]*?</think>\s*", "", result)
        # If <think> was opened but never closed, strip from <think> onwards
        if "<think>" in result:
            result = result[: result.index("<think>")]
        result = result.strip()

    return result


async def openai_complete(
    prompt,
    system_prompt=None,
    history_messages=None,
    keyword_extraction=False,
    **kwargs,
) -> str:
    model = kwargs.pop("model", None)
    if not model:
        raise ValueError("LLM model must be specified. Configure a model in Settings.")

    # Save audit context before it's popped inside openai_complete_if_cache
    folder_id = kwargs.get("folder_id")
    thread_uuid = kwargs.get("thread_uuid")

    result = await openai_complete_if_cache(
        model,
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages,
        folder_id_for_audit=folder_id,
        thread_uuid_for_audit=thread_uuid,
        **kwargs,
    )
    if keyword_extraction:
        return locate_json_string_body_from_string(result)
    return result


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=4, max=10),
    retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout)),
)
async def openai_complete_stream(
    prompt,
    system_prompt=None,
    history_messages=None,
    base_url=None,
    api_key=None,
    **kwargs,
):
    api_key_val = api_key or os.getenv("OPENAI_API_KEY")
    base_url_val = base_url or os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")

    openai_async_client = _get_openai_async_client(
        api_key=api_key_val, base_url=base_url_val, timeout=300.0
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
    # Reasoning 2-way toggle: hybrid models get enabled/disabled, others stripped
    enable_reasoning = kwargs.pop("enable_reasoning", False)
    if base_url_val and ("openrouter" in base_url_val or "deepinfra" in base_url_val):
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

    model = kwargs.pop("model", None)
    if not model:
        raise ValueError(
            "LLM model must be specified for streaming. Configure a model in Settings."
        )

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

    llmlingua_enabled = kwargs.pop("llmlingua_enabled", False)
    llmlingua_endpoint = kwargs.pop("llmlingua_endpoint", "http://100.77.58.23:8082/compress")
    llmlingua_ratio = kwargs.pop("llmlingua_ratio", 0.5)

    llmlingua_trace_event = None
    if llmlingua_enabled and prompt:
        import time

        import httpx

        start_time = time.time()
        try:
            from pathyderm.lib.utils import logger

            logger.info(
                f"LLMLingua: Compressing prompt via {llmlingua_endpoint} (ratio: {llmlingua_ratio})"
            )

            # Find the user message in messages array to replace it
            user_msg_idx = -1
            for i, m in enumerate(messages):
                if m.get("role") == "user":
                    user_msg_idx = i
                    break

            async with httpx.AsyncClient(timeout=120.0) as client:
                _resp = await client.post(
                    llmlingua_endpoint, json={"prompt": prompt, "rate": llmlingua_ratio}
                )
                if _resp.status_code == 200:
                    _data = _resp.json()
                    _compressed = _data.get("compressed_prompt") or _data.get("compressed_text")
                    if _compressed:
                        _orig_len = len(prompt)
                        _new_len = len(_compressed)
                        prompt = _compressed
                        if user_msg_idx != -1:
                            messages[user_msg_idx]["content"] = prompt

                        elapsed = time.time() - start_time
                        logger.info(
                            f"LLMLingua: Success! {_orig_len} -> {_new_len} chars in {elapsed:.2f}s."
                        )

                        llmlingua_trace_event = (
                            json.dumps(
                                {
                                    "type": "tool_execute",
                                    "step": {
                                        "title": f"LLMLingua Compressor ({_orig_len} ➔ {_new_len} chars)",
                                        "tool": "LLMLingua",
                                        "input": {
                                            "rate": llmlingua_ratio,
                                            "original_chars": _orig_len,
                                        },
                                        "output": f"Compressed from {_orig_len} to {_new_len} chars. Target Ratio: {llmlingua_ratio}. Achieved: {(_new_len / _orig_len):.2f}",
                                        "metadata": {"duration_s": elapsed},
                                    },
                                }
                            )
                            + "\n"
                        )
                else:
                    logger.warning(f"LLMLingua returned status {_resp.status_code}: {_resp.text}")
        except Exception as e:
            logger.warning(
                f"LLMLingua compression failed ({e}). Proceeding with uncompressed prompt."
            )

    # Enforce streaming usage to get token counts at the end of the stream
    stream_opts = kwargs.pop("stream_options", {})
    stream_opts["include_usage"] = True
    # Track usage stats
    # Variables audit_folder_id and audit_thread_uuid are already saved above
    try:
        response = await openai_async_client.chat.completions.create(
            model=model, messages=messages, stream=True, stream_options=stream_opts, **kwargs
        )
    except BadRequestError as e:
        if "max_tokens" in str(e) and "max_completion_tokens" in str(e) and "max_tokens" in kwargs:
            kwargs["max_completion_tokens"] = kwargs.pop("max_tokens")
            response = await openai_async_client.chat.completions.create(
                model=model, messages=messages, stream=True, stream_options=stream_opts, **kwargs
            )
        else:
            raise e

    is_reasoning = False
    parsing_thinking_in_content = False
    content_buffer = ""
    history_buffer = ""
    loop_detected = False

    if llmlingua_trace_event:
        yield llmlingua_trace_event

    async for chunk in response:
        if chunk.choices:
            delta = chunk.choices[0].delta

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

                history_buffer += content
                if len(history_buffer) > 3000:
                    history_buffer = history_buffer[-3000:]

                if len(history_buffer) >= 600:
                    tail = history_buffer[-150:]
                    if history_buffer.count(tail) >= 4:
                        from pathyderm.lib.utils import logger

                        logger.warning(
                            f"Generative loop detected in the stream of model {model}. Interrupting."
                        )
                        loop_detected = True
                        break

                # Always buffer content and filter <think>...</think> inline.
                # This covers both:
                #   1) Native reasoning providers that mirror <think> in content
                #   2) Local models (e.g. Qwen) that emit <think> directly in content
                #      without setting reasoning_content at all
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

        # Extract usage via audit_logger
        if hasattr(chunk, "usage") and chunk.usage:
            import asyncio

            from .audit_logger import log_token_usage_async

            t_tokens = getattr(chunk.usage, "total_tokens", 0)
            if t_tokens > 0:
                prompt_t = getattr(chunk.usage, "prompt_tokens", 0)
                completion_t = getattr(chunk.usage, "completion_tokens", 0)

                completion_details = getattr(chunk.usage, "completion_tokens_details", None)
                reasoning_t = (
                    getattr(completion_details, "reasoning_tokens", 0) if completion_details else 0
                )

                asyncio.create_task(  # noqa: RUF006 - fire-and-forget background task
                    log_token_usage_async(
                        model=model,
                        prompt_tokens=prompt_t,
                        completion_tokens=completion_t,
                        reasoning_tokens=reasoning_t,
                        total_tokens=t_tokens,
                        folder_id=audit_folder_id,
                        thread_uuid=audit_thread_uuid,
                    )
                )

    if is_reasoning:
        yield "\n</think>\n"

    if content_buffer and not parsing_thinking_in_content:
        yield content_buffer

    if loop_detected:
        yield "\n\n[WARNING: The model entered a repetitive reasoning loop and was interrupted for safety.]\n"


@wrap_embedding_func_with_attrs(embedding_dim=1536, max_token_size=8191)
@retry(
    # Increased 2→5 attempts: DeepInfra/other shared providers
    # return 429 "Model busy" in load spikes. With 2 attempts and max=10s
    # (old), RetryError propagated in <25s. With 5 attempts and max=30s,
    # we cover ~2min window — typical time of provider to recover.
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=30),
    retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout, TimeoutError)),
)
async def openai_embedding(
    texts: list[str],
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    max_async: int = 24,
    dimensions: int | None = None,
    **kwargs,
) -> np.ndarray:
    api_key_val = api_key or os.getenv("OPENAI_API_KEY")
    base_url_val = base_url or os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")

    openai_async_client = _get_openai_async_client(
        api_key=api_key_val, base_url=base_url_val, timeout=15.0
    )

    if not texts or not isinstance(texts, list):
        logger.warning(f"Invalid input to openai_embedding: {texts}")
        return np.array([])

    valid_texts = [t for t in texts if isinstance(t, str) and t.strip()]
    if not valid_texts:
        logger.warning("No valid texts to embed")
        return np.array([])

    v1 = kwargs.pop("folder_id", None)
    v2 = kwargs.pop("folder_id_for_audit", None)
    audit_folder_id = v1 or v2
    v3 = kwargs.pop("thread_uuid", None)
    v4 = kwargs.pop("thread_uuid_for_audit", None)
    audit_thread_uuid = v3 or v4

    # Batch embedding: group texts into batches to reduce HTTP roundtrips
    BATCH_SIZE = 32
    sem = asyncio.Semaphore(max_async if max_async and max_async > 0 else 24)

    async def _embed_batch(batch: list[str]) -> list[list[float]]:
        async with sem:
            create_kwargs = {
                "model": model,
                "input": batch,
                "encoding_format": "float",
            }
            if dimensions is not None:
                create_kwargs["dimensions"] = dimensions
            resp = await openai_async_client.embeddings.create(**create_kwargs)
            # Audit token usage
            if hasattr(resp, "usage") and resp.usage:
                from .audit_logger import log_token_usage_async

                t_tokens = getattr(resp.usage, "total_tokens", 0)
                asyncio.create_task(  # noqa: RUF006 - fire-and-forget background task
                    log_token_usage_async(
                        model=model,
                        prompt_tokens=t_tokens,
                        completion_tokens=0,
                        reasoning_tokens=0,
                        total_tokens=t_tokens,
                        folder_id=audit_folder_id,
                        thread_uuid=audit_thread_uuid,
                    )
                )
            # Sort by index to maintain order (API may return out of order)
            sorted_data = sorted(resp.data, key=lambda x: x.index)
            return [item.embedding for item in sorted_data]

    # Split valid_texts into batches and process concurrently
    batches = [valid_texts[i : i + BATCH_SIZE] for i in range(0, len(valid_texts), BATCH_SIZE)]
    batch_results = await asyncio.gather(*[_embed_batch(b) for b in batches])

    # Flatten results preserving order
    all_embeddings = []
    for batch_embs in batch_results:
        all_embeddings.extend(batch_embs)

    result = np.array(all_embeddings)

    # L2 normalize after Matryoshka truncation (safety net)
    if dimensions is not None and result.size > 0:
        norms = np.linalg.norm(result, axis=1, keepdims=True)
        norms = np.where(norms == 0, 1, norms)
        result = result / norms

    return result


@retry(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=60),
    retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout, Exception)),
)
async def openai_transcribe_audio(
    audio_file,
    model: str = "whisper-1",
    base_url: str | None = None,
    api_key: str | None = None,
) -> str:
    """Wrapper to transcribe an audio file using OpenAI's Audio API."""
    api_key_val = api_key or os.getenv("OPENAI_API_KEY")
    base_url_val = base_url or os.getenv("OPENAI_API_BASE", "https://api.openai.com/v1")

    openai_async_client = _get_openai_async_client(
        api_key=api_key_val, base_url=base_url_val, timeout=120.0
    )

    resp = await openai_async_client.audio.transcriptions.create(model=model, file=audio_file)

    return resp.text

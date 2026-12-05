import asyncio
import json
import os
import uuid

import httpx
import numpy as np
from google import genai
from google.genai import types
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_random_exponential,
)

from pathyderm.lib.utils import (
    locate_json_string_body_from_string,
    wrap_embedding_func_with_attrs,
)

GEMINI_CODE_ASSIST_ENDPOINT = "https://cloudcode-pa.googleapis.com"
GEMINI_CODE_ASSIST_FREE_TIER = "free-tier"
GEMINI_CODE_ASSIST_LEGACY_TIER = "legacy-tier"
GEMINI_CODE_ASSIST_SESSION_ID = str(uuid.uuid4())
GEMINI_CODE_ASSIST_SUPPORTED_MODELS = frozenset(
    {
        "gemini-3.1-pro-preview",
        "gemini-3-pro-preview",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    }
)


def _strip_pathrag_kwargs(kwargs: dict) -> tuple[dict, str | None, str | None]:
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
    kwargs.pop("response_format", None)
    return kwargs, audit_folder_id, audit_thread_uuid


def _resolve_configured_project_id() -> str | None:
    for key in (
        "PATHRAG_GEMINI_PROJECT_ID",
        "AGENT_RUNTIME_GEMINI_PROJECT_ID",
        "GOOGLE_CLOUD_PROJECT",
        "GCP_PROJECT",
    ):
        value = os.getenv(key)
        if value and value.strip():
            return value.strip()
    return None


def _normalize_project_id(value) -> str | None:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, dict):
        nested = value.get("id")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return None


def _resolve_effective_model(model: str) -> str:
    if not isinstance(model, str) or not model.strip():
        raise ValueError(
            "The Gemini model must be set explicitly. No automatic fallback is applied."
        )
    cleaned = model.strip()
    if "/" in cleaned:
        cleaned = cleaned.split("/", 1)[1]
    if cleaned.startswith("models/"):
        cleaned = cleaned.replace("models/", "", 1)
    return cleaned


def _validate_code_assist_model(model: str) -> None:
    if model in GEMINI_CODE_ASSIST_SUPPORTED_MODELS:
        return
    supported = ", ".join(sorted(GEMINI_CODE_ASSIST_SUPPORTED_MODELS))
    raise ValueError(
        f"Model '{model}' is not available on Gemini OAuth (Code Assist). Supported models: {supported}."
    )


def _build_code_assist_metadata(project_id: str | None, include_duet_project: bool = True) -> dict:
    metadata = {
        "ideType": "IDE_UNSPECIFIED",
        "platform": "PLATFORM_UNSPECIFIED",
        "pluginType": "GEMINI",
    }
    if project_id and include_duet_project:
        metadata["duetProject"] = project_id
    return metadata


def _pick_onboard_tier(allowed_tiers) -> str:
    if isinstance(allowed_tiers, list) and allowed_tiers:
        for tier in allowed_tiers:
            if (
                isinstance(tier, dict)
                and tier.get("isDefault")
                and isinstance(tier.get("id"), str)
                and tier.get("id").strip()
            ):
                return tier.get("id").strip()
        first = allowed_tiers[0]
        if isinstance(first, dict) and isinstance(first.get("id"), str) and first.get("id").strip():
            return first.get("id").strip()
    return GEMINI_CODE_ASSIST_LEGACY_TIER


def _raise_http_status_with_body(response: httpx.Response, context: str) -> None:
    if response.status_code < 400:
        return

    body = ""
    try:
        body = response.text
    except Exception:
        body = ""

    body_preview = body[:1200] if body else "<empty>"
    detail = f"{context} failed with HTTP {response.status_code}. Response body: {body_preview}"
    raise httpx.HTTPStatusError(detail, request=response.request, response=response)


async def _resolve_code_assist_project(
    client: httpx.AsyncClient,
    token: str,
    model: str,
) -> str:
    configured_project = _resolve_configured_project_id()
    effective_model = _resolve_effective_model(model)
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "User-Agent": f"GeminiCLI/0.0.0/{effective_model}",
        "x-activity-request-id": str(uuid.uuid4())[:8],
    }

    load_body = {
        "metadata": _build_code_assist_metadata(configured_project),
    }
    if configured_project:
        load_body["cloudaicompanionProject"] = configured_project

    load_resp = await client.post(
        f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal:loadCodeAssist",
        headers=headers,
        json=load_body,
    )

    if load_resp.status_code >= 400:
        if configured_project:
            return configured_project
        _raise_http_status_with_body(load_resp, "Gemini loadCodeAssist")

    try:
        load_payload = load_resp.json()
    except Exception:
        load_payload = {}

    managed_project = _normalize_project_id(load_payload.get("cloudaicompanionProject"))
    if managed_project:
        return managed_project

    current_tier = load_payload.get("currentTier")
    current_tier_id = current_tier.get("id") if isinstance(current_tier, dict) else None
    if isinstance(current_tier_id, str) and current_tier_id.strip():
        if configured_project:
            return configured_project
        raise ValueError(
            "Google Gemini requires a Google Cloud project. "
            "Set PATHRAG_GEMINI_PROJECT_ID or GOOGLE_CLOUD_PROJECT."
        )

    tier_id = _pick_onboard_tier(load_payload.get("allowedTiers"))
    if tier_id != GEMINI_CODE_ASSIST_FREE_TIER and not configured_project:
        raise ValueError(
            "Google Gemini requires a Google Cloud project. "
            "Set PATHRAG_GEMINI_PROJECT_ID or GOOGLE_CLOUD_PROJECT."
        )

    onboard_body = {
        "tierId": tier_id,
        "metadata": _build_code_assist_metadata(
            configured_project,
            include_duet_project=(tier_id != GEMINI_CODE_ASSIST_FREE_TIER),
        ),
    }
    if tier_id != GEMINI_CODE_ASSIST_FREE_TIER and configured_project:
        onboard_body["cloudaicompanionProject"] = configured_project

    onboard_resp = await client.post(
        f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal:onboardUser",
        headers=headers,
        json=onboard_body,
    )
    if onboard_resp.status_code >= 400:
        if configured_project:
            return configured_project
        _raise_http_status_with_body(onboard_resp, "Gemini onboardUser")

    try:
        onboard_payload = onboard_resp.json()
    except Exception:
        onboard_payload = {}

    if not onboard_payload.get("done") and isinstance(onboard_payload.get("name"), str):
        operation_name = onboard_payload["name"]
        for _ in range(10):
            await asyncio.sleep(5)
            poll_resp = await client.get(
                f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal/{operation_name}",
                headers=headers,
            )
            if poll_resp.status_code >= 400:
                break
            try:
                onboard_payload = poll_resp.json()
            except Exception:
                break
            if onboard_payload.get("done"):
                break

    response_obj = onboard_payload.get("response") if isinstance(onboard_payload, dict) else None
    project_obj = (
        response_obj.get("cloudaicompanionProject") if isinstance(response_obj, dict) else None
    )
    onboarded_project = _normalize_project_id(project_obj)
    if onboarded_project:
        return onboarded_project

    if configured_project:
        return configured_project

    raise ValueError(
        "Could not resolve Gemini Cloud Code project for OAuth request. "
        "Set PATHRAG_GEMINI_PROJECT_ID or GOOGLE_CLOUD_PROJECT and try again."
    )


def _build_contents(prompt, history_messages=None):
    contents = []
    for msg in history_messages or []:
        role = "user" if msg["role"] == "user" else "model"
        contents.append({"role": role, "parts": [{"text": msg["content"]}]})
    contents.append({"role": "user", "parts": [{"text": prompt}]})
    return contents


def _extract_text_from_gemini_response(payload: dict) -> str:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        return ""

    candidate = candidates[0] if isinstance(candidates[0], dict) else {}
    content = candidate.get("content") if isinstance(candidate, dict) else {}
    parts = content.get("parts") if isinstance(content, dict) else None
    if not isinstance(parts, list):
        return ""

    chunks = []
    for part in parts:
        if isinstance(part, dict) and isinstance(part.get("text"), str):
            chunks.append(part["text"])
    return "".join(chunks)


def _extract_usage(payload: dict) -> tuple[int, int, int]:
    usage = payload.get("usageMetadata")
    if not isinstance(usage, dict):
        return 0, 0, 0
    prompt_t = int(usage.get("promptTokenCount", 0) or 0)
    completion_t = int(usage.get("candidatesTokenCount", 0) or 0)
    total_t = int(usage.get("totalTokenCount", 0) or 0)
    return prompt_t, completion_t, total_t


def _build_code_assist_payload(
    model: str,
    project_id: str,
    prompt: str,
    system_prompt: str | None,
    history_messages,
    kwargs: dict,
) -> dict:
    effective_model = _resolve_effective_model(model)
    _validate_code_assist_model(effective_model)
    request_payload = {
        "contents": _build_contents(prompt, history_messages),
        "session_id": GEMINI_CODE_ASSIST_SESSION_ID,
    }

    generation_config = {}
    if kwargs.get("temperature") is not None:
        generation_config["temperature"] = kwargs.get("temperature")
    if kwargs.get("max_tokens") is not None:
        generation_config["maxOutputTokens"] = kwargs.get("max_tokens")
    if generation_config:
        request_payload["generationConfig"] = generation_config

    if system_prompt:
        request_payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}

    return {
        "project": project_id,
        "model": effective_model,
        "user_prompt_id": str(uuid.uuid4()),
        "request": request_payload,
    }


async def _log_usage(
    model: str, prompt_t: int, completion_t: int, total_t: int, folder_id, thread_uuid
):
    if total_t <= 0:
        return
    from .audit_logger import log_token_usage_async

    asyncio.create_task(  # noqa: RUF006 - fire-and-forget background task
        log_token_usage_async(
            model=model,
            prompt_tokens=prompt_t,
            completion_tokens=completion_t,
            reasoning_tokens=0,
            total_tokens=total_t,
            folder_id=folder_id,
            thread_uuid=thread_uuid,
        )
    )


@retry(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=60),
    retry=retry_if_exception_type(Exception),
)
async def gemini_complete_if_cache(
    model,
    prompt,
    system_prompt=None,
    history_messages=None,
    api_key=None,
    **kwargs,
):
    kwargs, audit_folder_id, audit_thread_uuid = _strip_pathrag_kwargs(kwargs)

    if api_key and api_key.startswith("oauth:"):
        token = api_key.split("oauth:", 1)[1]
        async with httpx.AsyncClient(timeout=120.0) as client:
            project_id = await _resolve_code_assist_project(
                client=client,
                token=token,
                model=model,
            )
            payload = _build_code_assist_payload(
                model=model,
                project_id=project_id,
                prompt=prompt,
                system_prompt=system_prompt,
                history_messages=history_messages,
                kwargs=kwargs,
            )
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": f"GeminiCLI/0.0.0/{_resolve_effective_model(model)}",
                "x-activity-request-id": str(uuid.uuid4())[:8],
            }
            response = await client.post(
                f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal:generateContent",
                headers=headers,
                json=payload,
            )
            _raise_http_status_with_body(response, "Gemini generateContent")
            body = response.json()

        if isinstance(body, dict) and isinstance(body.get("response"), dict):
            body = body["response"]

        prompt_t, completion_t, total_t = _extract_usage(body)
        await _log_usage(
            model=model,
            prompt_t=prompt_t,
            completion_t=completion_t,
            total_t=total_t,
            folder_id=audit_folder_id,
            thread_uuid=audit_thread_uuid,
        )
        return _extract_text_from_gemini_response(body)

    client = genai.Client(api_key=api_key or os.getenv("GEMINI_API_KEY"))

    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=kwargs.get("temperature", 0.7),
        max_output_tokens=kwargs.get("max_tokens", 2048),
    )

    contents = []
    for msg in history_messages or []:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part(text=msg["content"])]))

    contents.append(types.Content(role="user", parts=[types.Part(text=prompt)]))
    response = client.models.generate_content(
        model=model,
        contents=contents,
        config=config,
    )

    usage = getattr(response, "usage_metadata", None)
    if usage:
        prompt_t = getattr(usage, "prompt_token_count", 0)
        completion_t = getattr(usage, "candidates_token_count", 0)
        total_t = getattr(usage, "total_token_count", 0)
        await _log_usage(
            model=model,
            prompt_t=prompt_t,
            completion_t=completion_t,
            total_t=total_t,
            folder_id=audit_folder_id,
            thread_uuid=audit_thread_uuid,
        )

    return response.text


async def gemini_complete(
    prompt,
    system_prompt=None,
    history_messages=None,
    keyword_extraction=False,
    **kwargs,
) -> str:
    model = kwargs.pop("model", "gemini-pro")
    result = await gemini_complete_if_cache(
        model,
        prompt,
        system_prompt=system_prompt,
        history_messages=history_messages,
        **kwargs,
    )
    if keyword_extraction:
        return locate_json_string_body_from_string(result)
    return result


@retry(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=60),
    retry=retry_if_exception_type(Exception),
)
async def gemini_complete_stream(
    prompt,
    system_prompt=None,
    history_messages=None,
    api_key=None,
    **kwargs,
):
    model = kwargs.pop("model", "gemini-pro")
    kwargs, audit_folder_id, audit_thread_uuid = _strip_pathrag_kwargs(kwargs)

    if api_key and api_key.startswith("oauth:"):
        token = api_key.split("oauth:", 1)[1]
        accumulated_text = ""
        last_usage = (0, 0, 0)
        async with httpx.AsyncClient(timeout=120.0) as client:
            project_id = await _resolve_code_assist_project(
                client=client,
                token=token,
                model=model,
            )
            payload = _build_code_assist_payload(
                model=model,
                project_id=project_id,
                prompt=prompt,
                system_prompt=system_prompt,
                history_messages=history_messages,
                kwargs=kwargs,
            )
            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "User-Agent": f"GeminiCLI/0.0.0/{_resolve_effective_model(model)}",
                "x-activity-request-id": str(uuid.uuid4())[:8],
            }
            async with client.stream(
                "POST",
                f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal:streamGenerateContent?alt=sse",
                headers=headers,
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    await response.aread()
                    _raise_http_status_with_body(response, "Gemini streamGenerateContent")
                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    raw = line[5:].strip()
                    if not raw or raw == "[DONE]":
                        continue

                    try:
                        event = json.loads(raw)
                    except json.JSONDecodeError:
                        continue

                    chunk_payload = (
                        event.get("response")
                        if isinstance(event, dict) and isinstance(event.get("response"), dict)
                        else event
                    )
                    if not isinstance(chunk_payload, dict):
                        continue

                    chunk_text = _extract_text_from_gemini_response(chunk_payload)
                    if chunk_text:
                        if chunk_text.startswith(accumulated_text):
                            delta = chunk_text[len(accumulated_text) :]
                        else:
                            delta = chunk_text
                        accumulated_text = chunk_text
                        if delta:
                            yield delta

                    current_usage = _extract_usage(chunk_payload)
                    if current_usage[2] > 0:
                        last_usage = current_usage

        await _log_usage(
            model=model,
            prompt_t=last_usage[0],
            completion_t=last_usage[1],
            total_t=last_usage[2],
            folder_id=audit_folder_id,
            thread_uuid=audit_thread_uuid,
        )
        return

    client = genai.Client(api_key=api_key or os.getenv("GEMINI_API_KEY"))

    config = types.GenerateContentConfig(
        system_instruction=system_prompt,
        temperature=kwargs.get("temperature", 0.7),
        max_output_tokens=kwargs.get("max_tokens", 2048),
    )

    contents = []
    for msg in history_messages or []:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part(text=msg["content"])]))

    contents.append(types.Content(role="user", parts=[types.Part(text=prompt)]))
    response = client.models.generate_content_stream(
        model=model,
        contents=contents,
        config=config,
    )

    for chunk in response:
        if chunk.text:
            yield chunk.text

        if hasattr(chunk, "usage_metadata") and getattr(chunk, "usage_metadata", None):
            usage = chunk.usage_metadata
            prompt_t = getattr(usage, "prompt_token_count", 0)
            completion_t = getattr(usage, "candidates_token_count", 0)
            total_t = getattr(usage, "total_token_count", 0)

            # Google genai stream returns usage in multiple chunks sometimes, but typically the last one has the accumulated total.
            # We'll just launch it once if prompt_token_count > 0.
            if total_t > 0:
                await _log_usage(
                    model=model,
                    prompt_t=prompt_t,
                    completion_t=completion_t,
                    total_t=total_t,
                    folder_id=audit_folder_id,
                    thread_uuid=audit_thread_uuid,
                )


@wrap_embedding_func_with_attrs(embedding_dim=768, max_token_size=2048)
@retry(
    stop=stop_after_attempt(5),
    wait=wait_random_exponential(multiplier=1, max=60),
    retry=retry_if_exception_type(Exception),
)
async def gemini_embedding(
    texts: list[str],
    model: str = "models/embedding-001",
    api_key: str | None = None,
    **kwargs,
) -> np.ndarray:
    if api_key and api_key.startswith("oauth:"):
        raise ValueError(
            "Gemini CLI OAuth is currently supported for chat generation only. Configure a Gemini API key for embeddings."
        )

    client = genai.Client(api_key=api_key or os.getenv("GEMINI_API_KEY"))
    if model.startswith("models/"):
        model = model.replace("models/", "")

    v1 = kwargs.pop("folder_id", None)
    v2 = kwargs.pop("folder_id_for_audit", None)
    audit_folder_id = v1 or v2
    v3 = kwargs.pop("thread_uuid", None)
    v4 = kwargs.pop("thread_uuid_for_audit", None)
    audit_thread_uuid = v3 or v4

    response = client.models.embed_content(
        model=model,
        contents=texts,
        config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
    )

    # Estimate total tokens for gemini text since python client doesn't return usage for embed
    tokens_estimate = sum([len(t) // 4 for t in texts])
    import asyncio

    from .audit_logger import log_token_usage_async

    asyncio.create_task(  # noqa: RUF006 - fire-and-forget background task
        log_token_usage_async(
            model=model,
            prompt_tokens=tokens_estimate,
            completion_tokens=0,
            reasoning_tokens=0,
            total_tokens=tokens_estimate,
            folder_id=audit_folder_id,
            thread_uuid=audit_thread_uuid,
        )
    )

    embeddings = [item.values for item in response.embeddings]
    return np.array(embeddings)

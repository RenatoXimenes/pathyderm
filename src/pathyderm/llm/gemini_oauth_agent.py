import asyncio
import json
import logging
import os
import random
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

GEMINI_CODE_ASSIST_ENDPOINT = "https://cloudcode-pa.googleapis.com"
GEMINI_CODE_ASSIST_FREE_TIER = "free-tier"
GEMINI_CODE_ASSIST_LEGACY_TIER = "legacy-tier"
GEMINI_OAUTH_MIN_RETRY_DELAY_SECONDS = 1.0
GEMINI_OAUTH_MAX_RETRY_DELAY_SECONDS = 30.0
GEMINI_OAUTH_MAX_RETRIES = 2
GEMINI_OAUTH_MIN_REQUEST_INTERVAL_SECONDS = 1.0
GEMINI_CODE_ASSIST_SUPPORTED_MODELS = frozenset(
    {
        "gemini-3.1-pro-preview",
        "gemini-3-pro-preview",
        "gemini-3-flash-preview",
        "gemini-2.5-flash",
        "gemini-2.5-pro",
    }
)

_RETRY_DELAY_IN_TEXT_RE = re.compile(
    r"(?:reset\s+after|retry\s+after)\s+([0-9]+(?:\.[0-9]+)?)s",
    re.IGNORECASE,
)
oauth_logger = logging.getLogger("PathRAG_GeminiOAuth")


class GeminiOAuthHTTPError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def _resolve_effective_model(model: str) -> str:
    if not isinstance(model, str) or not model.strip():
        raise GeminiOAuthHTTPError(
            400,
            "O modelo Gemini deve ser definido explicitamente. Nenhum fallback automático é aplicado.",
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
    raise GeminiOAuthHTTPError(
        400,
        f"O modelo '{model}' não está disponível no Gemini OAuth (Code Assist). Modelos suportados: {supported}.",
    )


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


def _normalize_project_id(value: Any) -> str | None:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    if isinstance(value, dict):
        nested = value.get("id")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return None


def _build_metadata(project_id: str | None, include_duet_project: bool = True) -> dict:
    metadata = {
        "ideType": "IDE_UNSPECIFIED",
        "platform": "PLATFORM_UNSPECIFIED",
        "pluginType": "GEMINI",
    }
    if project_id and include_duet_project:
        metadata["duetProject"] = project_id
    return metadata


def _pick_onboard_tier(allowed_tiers: Any) -> str:
    if isinstance(allowed_tiers, list) and allowed_tiers:
        for tier in allowed_tiers:
            if isinstance(tier, dict) and tier.get("isDefault"):
                tid = tier.get("id")
                if isinstance(tid, str) and tid.strip():
                    return tid.strip()
        first = allowed_tiers[0]
        if isinstance(first, dict):
            tid = first.get("id")
            if isinstance(tid, str) and tid.strip():
                return tid.strip()
    return GEMINI_CODE_ASSIST_LEGACY_TIER


def _extract_token(api_key: str) -> str:
    raw = api_key.split("oauth:", 1)[1] if api_key.startswith("oauth:") else api_key
    if raw.startswith("ya29"):
        return raw
    return raw.split(":", 1)[0]


def _parse_positive_float(raw: Any, default: float) -> float:
    try:
        value = float(raw)
        if value > 0:
            return value
    except Exception:
        pass
    return float(default)


def _parse_nonnegative_int(raw: Any, default: int) -> int:
    try:
        value = int(raw)
        if value >= 0:
            return value
    except Exception:
        pass
    return int(default)


def _parse_duration_seconds(value: Any) -> float | None:
    if isinstance(value, (int, float)):
        f = float(value)
        return f if f > 0 else None
    if not isinstance(value, str):
        return None

    txt = value.strip()
    if not txt:
        return None

    # Google durations are often encoded as "3.669742767s".
    m = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)s", txt)
    if m:
        try:
            f = float(m.group(1))
            return f if f > 0 else None
        except Exception:
            return None

    try:
        f = float(txt)
        return f if f > 0 else None
    except Exception:
        return None


def _extract_retry_hint_seconds(
    response: httpx.Response, body_text: str, payload: Any
) -> float | None:
    hints: list[float] = []

    retry_after = response.headers.get("Retry-After")
    retry_after_seconds = _parse_duration_seconds(retry_after)
    if retry_after_seconds is not None:
        hints.append(retry_after_seconds)

    if isinstance(payload, dict):
        err = payload.get("error") if isinstance(payload.get("error"), dict) else None
        details = err.get("details") if isinstance(err, dict) else None
        if isinstance(details, list):
            for item in details:
                if not isinstance(item, dict):
                    continue
                item_type = str(item.get("@type") or "")
                if item_type.endswith("google.rpc.RetryInfo"):
                    sec = _parse_duration_seconds(item.get("retryDelay"))
                    if sec is not None:
                        hints.append(sec)
                if item_type.endswith("google.rpc.ErrorInfo"):
                    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else None
                    if meta:
                        sec = _parse_duration_seconds(meta.get("quotaResetDelay"))
                        if sec is not None:
                            hints.append(sec)

    for m in _RETRY_DELAY_IN_TEXT_RE.finditer(body_text or ""):
        try:
            sec = float(m.group(1))
            if sec > 0:
                hints.append(sec)
        except Exception:
            continue

    if not hints:
        return None

    return max(hints)


def _get_msg_value(msg: Any, key: str, default: Any = None) -> Any:
    if isinstance(msg, dict):
        return msg.get(key, default)
    return getattr(msg, key, default)


def _coerce_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get("type") == "text" or "text" in item:
                    parts.append(str(item.get("text", "")))
                else:
                    parts.append(str(item))
            else:
                parts.append(str(item))
        return "".join(parts)
    return str(content)


def _extract_tool_calls(message: Any) -> list[dict]:
    raw = _get_msg_value(message, "tool_calls", []) or []
    normalized = []
    for idx, call in enumerate(raw):
        if isinstance(call, dict):
            cid = call.get("id") or f"call_{idx}"
            fn = call.get("function") or {}
            name = fn.get("name") if isinstance(fn, dict) else None
            args = fn.get("arguments") if isinstance(fn, dict) else None
        else:
            cid = getattr(call, "id", None) or f"call_{idx}"
            fn = getattr(call, "function", None)
            name = getattr(fn, "name", None) if fn else None
            args = getattr(fn, "arguments", None) if fn else None

        if not name:
            continue
        normalized.append(
            {
                "id": str(cid),
                "name": str(name),
                "arguments": args
                if isinstance(args, str)
                else json.dumps(args or {}, ensure_ascii=False),
            }
        )
    return normalized


def _parse_tool_response_content(content: Any) -> Any:
    if isinstance(content, (dict, list)):
        return content
    text = _coerce_text(content)
    if not text:
        return {"content": ""}
    try:
        parsed = json.loads(text)
        if isinstance(parsed, (dict, list)):
            return parsed
    except Exception:
        pass
    return {"content": text}


def _to_gemini_contents(messages: list[Any]) -> tuple[str | None, list[dict]]:
    system_parts = []
    contents = []
    tool_call_name_by_id: dict[str, str] = {}

    pending_expected_calls: list[tuple[str, str]] = []
    pending_tool_responses: dict[str, dict] = {}
    pending_extra_parts: list[dict] = []

    def _flush_pending_tool_responses() -> None:
        nonlocal pending_expected_calls, pending_tool_responses, pending_extra_parts

        if pending_expected_calls:
            ordered_parts = []
            for call_id, call_name in pending_expected_calls:
                part = pending_tool_responses.get(call_id)
                if part is None:
                    part = {
                        "functionResponse": {
                            "name": str(call_name or "tool_result"),
                            "response": {"error": "Tool response missing for prior function call"},
                        }
                    }
                ordered_parts.append(part)

            if ordered_parts:
                contents.append({"role": "user", "parts": ordered_parts})

        if pending_extra_parts:
            contents.append({"role": "user", "parts": list(pending_extra_parts)})

        pending_expected_calls = []
        pending_tool_responses = {}
        pending_extra_parts = []

    for msg in messages or []:
        role = str(_get_msg_value(msg, "role", "")).lower()

        if role == "system":
            _flush_pending_tool_responses()
            txt = _coerce_text(_get_msg_value(msg, "content"))
            if txt:
                system_parts.append(txt)
            continue

        if role == "user":
            _flush_pending_tool_responses()
            txt = _coerce_text(_get_msg_value(msg, "content"))
            contents.append({"role": "user", "parts": [{"text": txt}]})
            continue

        if role == "assistant":
            _flush_pending_tool_responses()

            parts = []
            txt = _coerce_text(_get_msg_value(msg, "content"))
            if txt:
                parts.append({"text": txt})

            extracted_calls = _extract_tool_calls(msg)
            for tc in extracted_calls:
                tool_call_name_by_id[tc["id"]] = tc["name"]
                try:
                    args_obj = json.loads(tc["arguments"])
                    if not isinstance(args_obj, dict):
                        args_obj = {"value": args_obj}
                except Exception:
                    args_obj = {}

                parts.append(
                    {
                        "thoughtSignature": "skip_thought_signature_validator",
                        "functionCall": {
                            "name": tc["name"],
                            "args": args_obj,
                        },
                    }
                )

            if parts:
                contents.append({"role": "model", "parts": parts})

            if extracted_calls:
                pending_expected_calls = [
                    (str(tc["id"]), str(tc["name"])) for tc in extracted_calls
                ]
            continue

        if role == "tool":
            tool_call_id = str(_get_msg_value(msg, "tool_call_id", "") or "")
            tool_name = _get_msg_value(msg, "name") or tool_call_name_by_id.get(tool_call_id)
            if not tool_name:
                tool_name = "tool_result"

            response_payload = _parse_tool_response_content(_get_msg_value(msg, "content"))
            part = {
                "functionResponse": {
                    "name": str(tool_name),
                    "response": response_payload,
                }
            }

            if pending_expected_calls:
                expected_ids = {cid for cid, _ in pending_expected_calls}
                if tool_call_id and tool_call_id in expected_ids:
                    pending_tool_responses[tool_call_id] = part
                else:
                    first_unanswered = next(
                        (
                            cid
                            for cid, _ in pending_expected_calls
                            if cid not in pending_tool_responses
                        ),
                        None,
                    )
                    if first_unanswered:
                        pending_tool_responses[first_unanswered] = part
                    else:
                        pending_extra_parts.append(part)
            else:
                pending_extra_parts.append(part)
            continue

        _flush_pending_tool_responses()

    _flush_pending_tool_responses()

    system_text = "\n\n".join([s for s in system_parts if s.strip()]).strip()
    return (system_text or None), contents


def _to_gemini_tools(tools: Any) -> list[dict] | None:
    if not tools:
        return None

    declarations = []
    for item in tools:
        if not isinstance(item, dict):
            continue
        func = item.get("function") if item.get("type") == "function" else item.get("function")
        if not isinstance(func, dict):
            continue
        name = func.get("name")
        if not name:
            continue
        decl = {
            "name": str(name),
            "description": str(func.get("description", "")),
            "parameters": func.get("parameters", {"type": "object", "properties": {}}),
        }
        declarations.append(decl)

    if not declarations:
        return None
    return [{"functionDeclarations": declarations}]


def _map_finish_reason(reason: str | None) -> str | None:
    if not reason:
        return None
    reason = str(reason).upper()
    mapping = {
        "STOP": "stop",
        "MAX_TOKENS": "length",
        "SAFETY": "content_filter",
        "RECITATION": "content_filter",
    }
    return mapping.get(reason, reason.lower())


@dataclass
class _ToolFunction:
    name: str
    arguments: str


@dataclass
class _ToolCall:
    id: str
    function: _ToolFunction
    type: str = "function"


class _Message:
    def __init__(self, content: str | None, tool_calls: list[_ToolCall] | None = None):
        self.role = "assistant"
        self.content = content
        self.tool_calls = tool_calls or []

    def model_dump(self, exclude_unset: bool = True):
        payload = {"role": self.role}
        if self.content is not None:
            payload["content"] = self.content
        if self.tool_calls:
            payload["tool_calls"] = [
                {
                    "id": call.id,
                    "type": call.type,
                    "function": {
                        "name": call.function.name,
                        "arguments": call.function.arguments,
                    },
                }
                for call in self.tool_calls
            ]
        return payload


@dataclass
class _Choice:
    message: _Message
    finish_reason: str | None = None


@dataclass
class _Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass
class _Response:
    choices: list[_Choice]
    usage: _Usage


class _GeminiOAuthCompletions:
    def __init__(self, parent: "GeminiOAuthAgentClient"):
        self._parent = parent

    async def create(self, *, messages, model, tools=None, tool_choice=None, **kwargs):
        return await self._parent._create_completion(
            messages=messages,
            model=model,
            tools=tools,
            tool_choice=tool_choice,
            kwargs=kwargs,
        )


class _GeminiOAuthChat:
    def __init__(self, parent: "GeminiOAuthAgentClient"):
        self.completions = _GeminiOAuthCompletions(parent)


class GeminiOAuthAgentClient:
    def __init__(self, api_key: str, timeout: float = 300.0):
        self._token = _extract_token(api_key)
        self._timeout = timeout
        self._project_id: str | None = None
        self._session_id = str(uuid.uuid4())
        self._project_lock = asyncio.Lock()
        self._generate_lock = asyncio.Lock()
        self._last_generate_at = 0.0
        self._min_interval_seconds = _parse_positive_float(
            os.getenv("PATHRAG_GEMINI_OAUTH_MIN_INTERVAL_SECONDS"),
            GEMINI_OAUTH_MIN_REQUEST_INTERVAL_SECONDS,
        )
        self._max_retries = _parse_nonnegative_int(
            os.getenv("PATHRAG_GEMINI_OAUTH_MAX_RETRIES"),
            GEMINI_OAUTH_MAX_RETRIES,
        )
        self.chat = _GeminiOAuthChat(self)

    async def _post_generate_with_throttle(
        self, *, client: httpx.AsyncClient, headers: dict, envelope: dict
    ) -> httpx.Response:
        """Send OAuth generateContent with pacing and bounded retries.

        Guidance used here (Google docs):
        - Avoid synchronized spikes.
        - On transient failures, retry with minimum 1s delay and exponential backoff.
        - Keep retries bounded.
        """

        attempt = 0
        while True:
            async with self._generate_lock:
                now = time.monotonic()
                elapsed = now - self._last_generate_at
                wait_before = self._min_interval_seconds - elapsed
                if wait_before > 0:
                    await asyncio.sleep(wait_before)

                resp = await client.post(
                    f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal:generateContent",
                    headers=headers,
                    json=envelope,
                )
                self._last_generate_at = time.monotonic()

            if resp.status_code < 400:
                return resp

            retryable = resp.status_code in (429, 500, 502, 503, 504, 524)
            if not retryable or attempt >= self._max_retries:
                return resp

            body_text = ""
            body_payload: Any = {}
            try:
                body_text = resp.text or ""
            except Exception:
                body_text = ""
            try:
                body_payload = resp.json()
            except Exception:
                body_payload = {}

            base_delay = max(
                GEMINI_OAUTH_MIN_RETRY_DELAY_SECONDS,
                GEMINI_OAUTH_MIN_RETRY_DELAY_SECONDS * (2**attempt),
            )
            hinted_delay = _extract_retry_hint_seconds(resp, body_text, body_payload)
            wait_seconds = max(base_delay, hinted_delay or 0.0)
            wait_seconds = min(wait_seconds, GEMINI_OAUTH_MAX_RETRY_DELAY_SECONDS)
            wait_seconds += random.uniform(0.05, 0.35)

            oauth_logger.warning(
                "Gemini OAuth rate-limit/backoff: status=%s, attempt=%s/%s, wait=%.2fs",
                resp.status_code,
                attempt + 1,
                self._max_retries + 1,
                wait_seconds,
            )

            attempt += 1
            await asyncio.sleep(wait_seconds)

    async def _resolve_project(self, model: str) -> str:
        if self._project_id:
            return self._project_id

        async with self._project_lock:
            if self._project_id:
                return self._project_id

            effective_model = _resolve_effective_model(model)
            configured_project = _resolve_configured_project_id()
            headers = {
                "Authorization": f"Bearer {self._token}",
                "Content-Type": "application/json",
                "User-Agent": f"GeminiCLI/0.0.0/{effective_model}",
                "x-activity-request-id": str(uuid.uuid4())[:8],
            }

            async with httpx.AsyncClient(timeout=60.0) as client:
                load_body = {"metadata": _build_metadata(configured_project)}
                if configured_project:
                    load_body["cloudaicompanionProject"] = configured_project

                load_resp = await client.post(
                    f"{GEMINI_CODE_ASSIST_ENDPOINT}/v1internal:loadCodeAssist",
                    headers=headers,
                    json=load_body,
                )

                if load_resp.status_code >= 400:
                    if configured_project:
                        self._project_id = configured_project
                        return self._project_id
                    raise GeminiOAuthHTTPError(
                        load_resp.status_code,
                        f"Gemini OAuth loadCodeAssist failed: {load_resp.text[:1200]}",
                    )

                try:
                    load_payload = load_resp.json()
                except Exception:
                    load_payload = {}

                managed_project = _normalize_project_id(load_payload.get("cloudaicompanionProject"))
                if managed_project:
                    self._project_id = managed_project
                    return self._project_id

                current_tier = load_payload.get("currentTier")
                current_tier_id = current_tier.get("id") if isinstance(current_tier, dict) else None
                if isinstance(current_tier_id, str) and current_tier_id.strip():
                    if configured_project:
                        self._project_id = configured_project
                        return self._project_id

                tier_id = _pick_onboard_tier(load_payload.get("allowedTiers"))
                if tier_id != GEMINI_CODE_ASSIST_FREE_TIER and not configured_project:
                    raise GeminiOAuthHTTPError(
                        400,
                        "Gemini OAuth requires a Google Cloud project. Set PATHRAG_GEMINI_PROJECT_ID.",
                    )

                onboard_body = {
                    "tierId": tier_id,
                    "metadata": _build_metadata(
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
                        self._project_id = configured_project
                        return self._project_id
                    raise GeminiOAuthHTTPError(
                        onboard_resp.status_code,
                        f"Gemini OAuth onboardUser failed: {onboard_resp.text[:1200]}",
                    )

                try:
                    onboard_payload = onboard_resp.json()
                except Exception:
                    onboard_payload = {}

                if not onboard_payload.get("done") and isinstance(onboard_payload.get("name"), str):
                    operation_name = onboard_payload["name"]
                    for _ in range(8):
                        await asyncio.sleep(1.5)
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

                response_obj = (
                    onboard_payload.get("response") if isinstance(onboard_payload, dict) else None
                )
                project_obj = (
                    response_obj.get("cloudaicompanionProject")
                    if isinstance(response_obj, dict)
                    else None
                )
                onboarded_project = _normalize_project_id(project_obj)
                if onboarded_project:
                    self._project_id = onboarded_project
                    return self._project_id

                if configured_project:
                    self._project_id = configured_project
                    return self._project_id

                raise GeminiOAuthHTTPError(
                    400,
                    "Could not resolve Gemini OAuth project from Code Assist API.",
                )

    async def _create_completion(self, *, messages, model, tools, tool_choice, kwargs):
        effective_model = _resolve_effective_model(model)
        _validate_code_assist_model(effective_model)
        project_id = await self._resolve_project(effective_model)
        system_text, contents = _to_gemini_contents(messages)
        gemini_tools = _to_gemini_tools(tools)

        request_payload: dict[str, Any] = {
            "session_id": self._session_id,
            "contents": contents,
        }

        if system_text:
            request_payload["systemInstruction"] = {"parts": [{"text": system_text}]}

        generation_config = {}
        if kwargs.get("temperature") is not None:
            generation_config["temperature"] = kwargs.get("temperature")
        if kwargs.get("top_p") is not None:
            generation_config["topP"] = kwargs.get("top_p")
        if kwargs.get("max_tokens") is not None:
            generation_config["maxOutputTokens"] = kwargs.get("max_tokens")
        if kwargs.get("max_completion_tokens") is not None:
            generation_config["maxOutputTokens"] = kwargs.get("max_completion_tokens")
        if generation_config:
            request_payload["generationConfig"] = generation_config

        if gemini_tools:
            request_payload["tools"] = gemini_tools

        if isinstance(tool_choice, dict):
            function_name = (
                tool_choice.get("function", {}).get("name")
                if isinstance(tool_choice.get("function"), dict)
                else None
            )
            if function_name and gemini_tools:
                request_payload["toolConfig"] = {
                    "functionCallingConfig": {
                        "mode": "ANY",
                        "allowedFunctionNames": [function_name],
                    }
                }

        envelope = {
            "project": project_id,
            "model": effective_model,
            "user_prompt_id": str(uuid.uuid4()),
            "request": request_payload,
        }

        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "User-Agent": f"GeminiCLI/0.0.0/{effective_model}",
            "x-activity-request-id": str(uuid.uuid4())[:8],
        }

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await self._post_generate_with_throttle(
                client=client,
                headers=headers,
                envelope=envelope,
            )

        if resp.status_code >= 400:
            raise GeminiOAuthHTTPError(
                resp.status_code,
                f"Gemini OAuth generateContent failed: {resp.text[:1500]}",
            )

        payload = resp.json()
        if isinstance(payload, dict) and isinstance(payload.get("response"), dict):
            payload = payload["response"]

        candidates = payload.get("candidates", []) if isinstance(payload, dict) else []
        candidate = candidates[0] if candidates else {}
        content = candidate.get("content", {}) if isinstance(candidate, dict) else {}
        parts = content.get("parts", []) if isinstance(content, dict) else []

        text_chunks = []
        tool_calls = []
        for idx, part in enumerate(parts or []):
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                text_chunks.append(part["text"])
            if isinstance(part, dict) and isinstance(part.get("functionCall"), dict):
                fcall = part["functionCall"]
                name = str(fcall.get("name") or "")
                args = fcall.get("args", {})
                if not isinstance(args, dict):
                    args = {"value": args}
                tool_calls.append(
                    _ToolCall(
                        id=f"call_{uuid.uuid4().hex[:10]}_{idx}",
                        function=_ToolFunction(
                            name=name,
                            arguments=json.dumps(args, ensure_ascii=False),
                        ),
                    )
                )

        message_content = "".join(text_chunks) if text_chunks else None
        message = _Message(content=message_content, tool_calls=tool_calls)
        choice = _Choice(
            message=message,
            finish_reason=_map_finish_reason(
                candidate.get("finishReason") if isinstance(candidate, dict) else None
            ),
        )

        usage_payload = payload.get("usageMetadata", {}) if isinstance(payload, dict) else {}
        usage = _Usage(
            prompt_tokens=int(usage_payload.get("promptTokenCount", 0) or 0),
            completion_tokens=int(usage_payload.get("candidatesTokenCount", 0) or 0),
            total_tokens=int(usage_payload.get("totalTokenCount", 0) or 0),
        )

        return _Response(choices=[choice], usage=usage)


_CLIENT_CACHE: dict[tuple[str, float], GeminiOAuthAgentClient] = {}


def get_gemini_oauth_agent_client(api_key: str, timeout: float = 300.0) -> GeminiOAuthAgentClient:
    key = (api_key, timeout)
    if key not in _CLIENT_CACHE:
        _CLIENT_CACHE[key] = GeminiOAuthAgentClient(api_key=api_key, timeout=timeout)
    return _CLIENT_CACHE[key]

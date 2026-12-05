import logging
from collections.abc import Callable
from typing import Any


class ConfigResolver:
    def __init__(self, global_config: dict, agent_logger: logging.Logger):
        self.global_config = global_config
        self.agent_logger = agent_logger

        self.llm_kwargs = self.global_config.get("llm_model_kwargs", {}) or {}
        self.model_name = self.global_config.get("llm_model_name")
        self.api_key_val = self.llm_kwargs.get("api_key")
        self.base_url_val = self.llm_kwargs.get("base_url")

        # Determine provider API keys
        self.provider = (
            str(self.llm_kwargs.get("provider") or self.global_config.get("llm_provider") or "")
            .lower()
            .strip()
        )

        self._resolve_provider()
        self._resolve_api_keys()

        self.safe_kwargs = dict(self.llm_kwargs)
        for k in [
            "provider",
            "agent_mode",
            "vcd_mode",
            "thread_uuid",
            "thread_uuid_for_audit",
            "folder_id",
            "folder_id_for_audit",
            "namespace",
            "model",
            "api_key",
            "base_url",
            "temperature",
            "top_p",
            "enable_reasoning",
            "enable_reasoning_main",
            "enable_reasoning_worker",
            "enable_reasoning_keyword",
        ]:
            self.safe_kwargs.pop(k, None)

        _addon = self.global_config.get("addon_params", {})
        self.reasoning_main = _addon.get("enable_reasoning_main", False)
        self.reasoning_worker = _addon.get("enable_reasoning_worker", False)
        self.reasoning_keyword = _addon.get("enable_reasoning_keyword", False)
        self.show_reasoning_main = _addon.get("show_reasoning_main", True)

        self.main_client = None

    def _resolve_provider(self):
        if not self.provider:
            _model_name_l = str(self.model_name or "").lower()
            if _model_name_l.startswith("openrouter/") or _model_name_l.startswith("openrouter:"):
                self.provider = "openrouter"
            elif _model_name_l.startswith("deepseek/") or _model_name_l.startswith("deepseek:"):
                self.provider = "deepseek"
            elif _model_name_l.startswith("mimo/") or _model_name_l.startswith("mimo:"):
                self.provider = "mimo"
            elif _model_name_l.startswith("moonshot/") or _model_name_l.startswith("moonshot:"):
                self.provider = "moonshot"
            elif (
                _model_name_l.startswith("gpt-")
                or _model_name_l.startswith("o1")
                or _model_name_l.startswith("o3")
            ):
                self.provider = "openai"
            elif "gemini" in _model_name_l:
                self.provider = "gemini"

        if (
            not self.provider
            and isinstance(self.api_key_val, str)
            and self.api_key_val.startswith("oauth:")
        ):
            if "gemini" in str(self.model_name or "").lower():
                self.provider = "gemini"
            else:
                raise ValueError(
                    "Provider is required for OAuth keys. Define llm_model_kwargs.provider explicitly."
                )

    def _resolve_api_keys(self):
        if not self.api_key_val:
            kw_keys = self.global_config.get("keyword_extraction_api_keys", {})
            if self.provider == "openai":
                self.api_key_val = kw_keys.get("openai")
            elif self.provider == "openrouter":
                self.api_key_val = kw_keys.get("openrouter")
                self.base_url_val = self.base_url_val or "https://openrouter.ai/api/v1"
            elif self.provider == "deepseek":
                self.api_key_val = kw_keys.get("deepseek")
                self.base_url_val = self.base_url_val or "https://api.deepseek.com"
            elif self.provider in ["gemini", "google_oauth"]:
                self.api_key_val = kw_keys.get(self.provider)
                self.base_url_val = (
                    self.base_url_val or "https://generativelanguage.googleapis.com/v1beta/openai/"
                )
            elif self.provider == "openai_oauth":
                self.api_key_val = kw_keys.get("openai_oauth")
            elif self.provider == "mimo":
                self.api_key_val = kw_keys.get("mimo")
                self.base_url_val = self.base_url_val or "https://mimo.ai/api/v1"
            elif self.provider == "moonshot":
                self.api_key_val = kw_keys.get("moonshot")
                self.base_url_val = self.base_url_val or "https://api.moonshot.cn/v1"
            elif self.provider == "custom":
                self.api_key_val = kw_keys.get("custom")

    def build_completion_args(
        self, mdl: str, overrides: dict | None = None, role: str = "main"
    ) -> dict:
        from pathyderm.llm.model_registry import ModelRegistry

        args = dict(self.safe_kwargs)
        if overrides:
            args.update(overrides)
        if "temperature" not in args:
            args["temperature"] = 0.1
        if "max_tokens" not in args:
            args["max_tokens"] = 4000

        reasoning_type = ModelRegistry.classify_reasoning(mdl, self.provider)

        _role_reasoning = {
            "main": self.reasoning_main,
            "worker": self.reasoning_worker,
            "keyword": self.reasoning_keyword,
        }.get(role, False)

        if reasoning_type == "native":
            args.pop("temperature", None)
            args.pop("top_p", None)

        if (
            reasoning_type == "hybrid"
            and ("openrouter" in self.provider or "deepinfra" in self.provider)
            and _role_reasoning
        ):
            existing_extra = args.pop("extra_body", {}) or {}
            existing_extra["reasoning"] = {"enabled": True, "effort": "medium"}
            if role == "main":
                existing_extra["include_reasoning"] = self.show_reasoning_main
            else:
                existing_extra["include_reasoning"] = False
            args["extra_body"] = existing_extra

        args["model"] = mdl

        if ("openrouter" in self.provider or "openrouter" in mdl) and "extra_headers" not in args:
            args["extra_headers"] = {
                "HTTP-Referer": "https://pathrag.ai",
                "X-Title": "PathRAG",
            }

        if (
            self.provider == "custom"
            or "custom" in mdl.lower()
            or "localhost" in str(self.llm_kwargs.get("base_url", ""))
        ):
            args["frequency_penalty"] = args.get("frequency_penalty", 0.6)
            args["presence_penalty"] = args.get("presence_penalty", 0.6)
            existing_extra = args.get("extra_body", {}) or {}
            if "repetition_penalty" not in existing_extra:
                existing_extra["repetition_penalty"] = 1.15
            args["extra_body"] = existing_extra
            if "stop" not in args:
                args["stop"] = ["<|im_end|>", "<|eot_id|>", "</s>", "<|endoftext|>"]

        return args

    def get_main_client(self) -> Any:
        if self.main_client is not None:
            return self.main_client

        from pathyderm.llm.gemini_oauth_agent import get_gemini_oauth_agent_client
        from pathyderm.llm.openai import _get_openai_async_client

        if not self.api_key_val:
            self.agent_logger.warning(
                f"[ProviderSetup] API key not found in Settings for provider '{self.provider}'. "
                f"Configure it at http://localhost:3000/settings"
            )

        if not self.base_url_val:
            _provider_base_urls = {
                "openrouter": "https://openrouter.ai/api/v1",
                "deepseek": "https://api.deepseek.com/v1",
                "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "google_oauth": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "deepinfra": "https://api.deepinfra.com/v1/openai",
                "mimo": "https://api.xiaomimimo.com/v1",
                "moonshot": "https://api.moonshot.cn/v1",
                "openai": "https://api.openai.com/v1",
                "openai_oauth": "https://api.openai.com/v1",
            }
            self.base_url_val = _provider_base_urls.get(self.provider)
            if not self.base_url_val and self.provider != "custom":
                self.base_url_val = "https://api.openai.com/v1"

        if (
            self.provider in ("gemini", "google_oauth")
            and isinstance(self.api_key_val, str)
            and self.api_key_val.startswith("oauth:")
        ):
            self.main_client = get_gemini_oauth_agent_client(self.api_key_val, 300.0)
        else:
            self.main_client = _get_openai_async_client(self.api_key_val, self.base_url_val, 300.0)

        return self.main_client

    def resolve_worker_config(self, role="worker") -> tuple[Any, str]:
        addon = self.global_config.get("addon_params", {})

        if role == "worker":
            model_str = (
                self.global_config.get("worker_agent_model")
                or addon.get("worker_agent_model")
                or self.global_config.get("keyword_extraction_model")
                or addon.get("keyword_extraction_model")
                or self.model_name
            )
        else:
            model_str = (
                self.global_config.get("keyword_extraction_model")
                or addon.get("keyword_extraction_model")
                or self.model_name
            )

        if ":" not in model_str:
            return (self.get_main_client(), model_str)

        pvd, mdl = model_str.split(":", 1)

        kw_keys = self.global_config.get("keyword_extraction_api_keys") or addon.get(
            "keyword_extraction_api_keys", {}
        )
        _ak = kw_keys.get(pvd)
        _base = None

        if not _ak:
            self.agent_logger.warning(
                f"[WorkerConfig] API key not found in Settings for provider '{pvd}'. "
                f"Configure it at http://localhost:3000/settings"
            )

        _provider_base_urls = {
            "openrouter": "https://openrouter.ai/api/v1",
            "deepseek": "https://api.deepseek.com/v1",
            "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "google_oauth": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "deepinfra": "https://api.deepinfra.com/v1/openai",
            "mimo": "https://api.xiaomimimo.com/v1",
            "moonshot": "https://api.moonshot.cn/v1",
            "openai": "https://api.openai.com/v1",
            "openai_oauth": "https://api.openai.com/v1",
        }

        if pvd == "custom":
            _base = self.base_url_val or self.llm_kwargs.get("base_url")
            if mdl in ("custom-model", "custom"):
                mdl = self.model_name
                # Deduplicate log: first resolution only (model_str, mdl, _base)
                # per resolver instance. Reduces noise — previously it logged
                # once per LLM call (~20x/session identical).
                if not hasattr(self, "_logged_custom_resolutions"):
                    self._logged_custom_resolutions = set()
                _key = (model_str, mdl, _base)
                if _key not in self._logged_custom_resolutions:
                    self._logged_custom_resolutions.add(_key)
                    self.agent_logger.info(
                        f"[WorkerConfig] Custom provider: resolved '{model_str}' → model='{mdl}', base_url='{_base}'"
                    )
        else:
            _base = _provider_base_urls.get(pvd, "https://api.openai.com/v1")

        from pathyderm.llm.gemini_oauth_agent import get_gemini_oauth_agent_client
        from pathyderm.llm.openai import _get_openai_async_client

        if (
            ("gemini" in pvd or "google_oauth" in pvd)
            and isinstance(_ak, str)
            and _ak.startswith("oauth:")
        ):
            c = get_gemini_oauth_agent_client(_ak, 300.0)
        else:
            c = _get_openai_async_client(_ak, _base, 300.0)
        return c, mdl

    async def fast_model_func(
        self,
        prompt_text: str,
        system_prompt: str = "",
        _prof_start: Callable | None = None,
        _prof_end: Callable | None = None,
    ):
        fast_client, fast_model = self.resolve_worker_config("distill")
        temp_msg = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt_text},
        ]
        _sp_fast = None
        if _prof_start:
            _sp_fast = _prof_start(
                f"LLM Fast ({fast_model})",
                "Layer 3 (Single Shot)",
                "fast_llm_call",
                prompt_text[:200],
            )
            _sp_fast["system_prompt"] = system_prompt[:500]
            _sp_fast["user_prompt"] = prompt_text[:500]

        res = await fast_client.chat.completions.create(
            messages=temp_msg, **self.build_completion_args(fast_model)
        )
        result = res.choices[0].message.content

        if _prof_end and _sp_fast:
            _prof_end(_sp_fast, result[:300] if result else "")
            _sp_fast["full_response"] = result[:1000] if result else ""

        return result

    def get_search_worker_model(self) -> str:
        _, m = self.resolve_worker_config("distill")
        return m

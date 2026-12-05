"""
LiteLLM Model Data — Leaf Module (zero pathrag imports).

Provides a singleton cache of the LiteLLM community-maintained model pricing
and capability database (~2600 models). Data is fetched from GitHub once,
cached to disk for 24h, and served from memory thereafter.

Usage:
    from pathyderm.llm.litellm_data import litellm_lookup, litellm_get_context_window

    info = litellm_lookup("openai", "gpt-4o")
    # → {"input_cost_per_1m": 2.5, "output_cost_per_1m": 10.0, "max_input_tokens": 128000, ...}

    ctx = litellm_get_context_window("openai", "gpt-4o")
    # → 128000
"""

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

logger = logging.getLogger(__name__)

_LITELLM_URL = (
    "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
)
_CACHE_PATH = "/tmp/litellm_models.json"
_CACHE_TTL_SECONDS = 24 * 60 * 60  # 24 hours
_FETCH_TIMEOUT = 5  # seconds


@dataclass
class LiteLLMModelInfo:
    """Typed view over a LiteLLM model entry. All fields have safe defaults."""

    input_cost_per_1m: float = 0.0
    output_cost_per_1m: float = 0.0
    max_input_tokens: int = 128_000
    max_output_tokens: int = 4_096
    supports_function_calling: bool = True
    supports_vision: bool = False
    supports_reasoning: bool = False
    output_vector_size: int | None = None
    mode: str = "chat"
    litellm_provider: str = ""


# Provider name mapping: PathRAG provider → LiteLLM key prefix
_PROVIDER_PREFIX_MAP: dict[str, str] = {
    "openai": "",  # OpenAI models have no prefix in LiteLLM
    "anthropic": "",  # Anthropic models have no prefix
    "gemini": "gemini",
    "deepseek": "deepseek",
    "deepinfra": "deepinfra",
    "openrouter": "openrouter",
    "mistral": "mistral",
    "groq": "groq",
    "together": "together_ai",
    "fireworks": "fireworks_ai",
    "xai": "xai",
    "perplexity": "perplexity",
    "cohere": "cohere",
}


class _LiteLLMCache:
    """Thread-safe singleton cache for LiteLLM model data."""

    _instance: Optional["_LiteLLMCache"] = None
    _lock = threading.Lock()

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._last_fetch: float = 0.0
        self._loading = False

    @classmethod
    def get(cls) -> "_LiteLLMCache":
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = cls()
        return cls._instance

    def _is_stale(self) -> bool:
        return (time.time() - self._last_fetch) > _CACHE_TTL_SECONDS

    def _try_load_disk_cache(self) -> bool:
        """Load from disk cache if fresh enough."""
        try:
            if not os.path.exists(_CACHE_PATH):
                return False
            mtime = os.path.getmtime(_CACHE_PATH)
            if (time.time() - mtime) > _CACHE_TTL_SECONDS:
                return False
            with open(_CACHE_PATH, encoding="utf-8") as f:
                self._data = json.load(f)
            self._last_fetch = mtime
            logger.info(f"[LiteLLM] Loaded {len(self._data)} models from disk cache")
            return True
        except Exception as e:
            logger.debug(f"[LiteLLM] Disk cache load failed: {e}")
            return False

    def _fetch_remote(self) -> bool:
        """Fetch from GitHub with timeout. Returns True on success."""
        try:
            import urllib.request

            req = urllib.request.Request(
                _LITELLM_URL,
                headers={"User-Agent": "PathRAG/1.0"},
            )
            with urllib.request.urlopen(req, timeout=_FETCH_TIMEOUT) as resp:
                raw = resp.read().decode("utf-8")
            data = json.loads(raw)
            if not isinstance(data, dict) or len(data) < 100:
                logger.warning(f"[LiteLLM] Fetched data looks invalid ({len(data)} entries)")
                return False
            self._data = data
            self._last_fetch = time.time()
            # Persist to disk for next startup
            try:
                with open(_CACHE_PATH, "w", encoding="utf-8") as f:
                    json.dump(data, f)
            except Exception as disk_err:
                logger.debug(f"[LiteLLM] Failed to persist to disk: {disk_err}")
            logger.info(f"[LiteLLM] Fetched {len(data)} models from GitHub")
            return True
        except Exception as e:
            logger.warning(f"[LiteLLM] Remote fetch failed: {e}")
            return False

    def ensure_loaded(self) -> None:
        """Ensure data is loaded (from disk cache or remote). Non-blocking if already loaded."""
        if self._data and not self._is_stale():
            return
        if self._loading:
            return  # another thread is fetching
        with self._lock:
            if self._data and not self._is_stale():
                return
            self._loading = True
            try:
                if not self._try_load_disk_cache():
                    self._fetch_remote()
            finally:
                self._loading = False

    def lookup_raw(self, key: str) -> dict[str, Any] | None:
        """Direct key lookup."""
        self.ensure_loaded()
        return self._data.get(key)

    def get_all_data(self) -> dict[str, Any]:
        """Return the full dataset (for frontend bulk operations)."""
        self.ensure_loaded()
        return self._data


def _parse_model_info(raw: dict[str, Any]) -> LiteLLMModelInfo:
    """Convert a raw LiteLLM JSON entry to our typed dataclass."""
    input_per_token = raw.get("input_cost_per_token", 0) or 0
    output_per_token = raw.get("output_cost_per_token", 0) or 0

    return LiteLLMModelInfo(
        input_cost_per_1m=round(float(input_per_token) * 1_000_000, 3),
        output_cost_per_1m=round(float(output_per_token) * 1_000_000, 3),
        max_input_tokens=int(raw.get("max_input_tokens", 128_000) or 128_000),
        max_output_tokens=int(raw.get("max_output_tokens", 4_096) or 4_096),
        supports_function_calling=bool(raw.get("supports_function_calling", True)),
        supports_vision=bool(raw.get("supports_vision", False)),
        supports_reasoning=bool(raw.get("supports_reasoning", False)),
        output_vector_size=(
            int(raw["output_vector_size"]) if raw.get("output_vector_size") else None
        ),
        mode=str(raw.get("mode", "chat")),
        litellm_provider=str(raw.get("litellm_provider", "")),
    )


def litellm_lookup(provider: str, model_id: str) -> LiteLLMModelInfo | None:
    """
    Look up a model's info from the LiteLLM database.

    Tries multiple key strategies:
      1. Exact: model_id (e.g. "gpt-4o")
      2. Prefixed: provider/model_id (e.g. "gemini/gemini-2.5-flash")
      3. litellm_provider match with substring (last resort)

    Returns None if not found (callers should fall back to their own defaults).
    """
    cache = _LiteLLMCache.get()
    data = cache.get_all_data()
    if not data:
        return None

    # Strategy 1: exact key match
    raw = data.get(model_id)
    if raw and isinstance(raw, dict):
        return _parse_model_info(raw)

    # Strategy 2: prefixed key match
    prefix = _PROVIDER_PREFIX_MAP.get(provider, provider)
    if prefix:
        prefixed_key = f"{prefix}/{model_id}"
        raw = data.get(prefixed_key)
        if raw and isinstance(raw, dict):
            return _parse_model_info(raw)

    # Strategy 3: litellm_provider + substring match (expensive, last resort)
    litellm_prov = prefix or provider
    model_lower = model_id.lower()
    for key, val in data.items():
        if not isinstance(val, dict):
            continue
        if val.get("litellm_provider") != litellm_prov:
            continue
        if key.lower() == model_lower or model_lower in key.lower():
            return _parse_model_info(val)

    return None


def litellm_get_context_window(provider: str, model_id: str, default: int = 128_000) -> int:
    """Quick helper: returns max_input_tokens for a model, or default."""
    info = litellm_lookup(provider, model_id)
    if info and info.max_input_tokens > 0:
        return info.max_input_tokens
    return default


def litellm_get_pricing(provider: str, model_id: str) -> tuple[float, float] | None:
    """Quick helper: returns (input_cost_per_1m, output_cost_per_1m) or None."""
    info = litellm_lookup(provider, model_id)
    if info and (info.input_cost_per_1m > 0 or info.output_cost_per_1m > 0):
        return (info.input_cost_per_1m, info.output_cost_per_1m)
    return None

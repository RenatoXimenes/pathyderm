"""
Cross-Encoder Re-Ranking Module (HuggingFace offline).

Absolute traceability: the model used is ALWAYS decided by explicit user
configuration. There is no hidden default — if the config is not set, the
reranker is disabled (returns None) and call sites decide how to
proceed (skip rerank or fail). All usage is logged with the model name.
"""

import logging
import threading

import torch

from pathyderm.retrieval.reranker_catalog import get_reranker_info

agent_logger = logging.getLogger("PathRAG_Agent")


def _select_device(model_name: str) -> str:
    """Choose GPU if there is CUDA and VRAM free enough; otherwise CPU.

    Since the local LLM (Qwen via llama.cpp) may be consuming the GPU, we
    DO NOT grab it just because it is available — check `mem_get_info()` first.
    Threshold comes from the catalog (ram_mb metadata); if the model is not in the
    catalog, uses a 1 GB margin.
    """
    if not torch.cuda.is_available():
        agent_logger.info(f"[CrossEncoder:{model_name}] CUDA unavailable → CPU")
        return "cpu"

    info = get_reranker_info(model_name)
    needed_mb = (info.ram_mb if info else 1024) + 256  # overhead margin

    try:
        free_bytes, total_bytes = torch.cuda.mem_get_info()
        free_mb = free_bytes // (1024 * 1024)
        total_mb = total_bytes // (1024 * 1024)
    except Exception as e:
        agent_logger.warning(f"[CrossEncoder:{model_name}] failed reading VRAM ({e}) → CPU")
        return "cpu"

    if free_mb >= needed_mb:
        agent_logger.info(
            f"[CrossEncoder:{model_name}] GPU free: {free_mb}/{total_mb} MB "
            f"(needs ~{needed_mb} MB) → CUDA"
        )
        return "cuda"

    agent_logger.info(
        f"[CrossEncoder:{model_name}] GPU busy: only {free_mb}/{total_mb} MB "
        f"free (needs ~{needed_mb} MB, probably a local LLM) → CPU"
    )
    return "cpu"


class LocalCrossEncoderReranker:
    """Per-model instance of a Cross-Encoder. Lazy-loaded offline on CPU/GPU.

    Device decided dynamically at load time (GPU if free,
    CPU if occupied by the LLM). DO NOT use directly — pass through
    `get_cross_encoder(model_name)` to get the shared instance.
    """

    def __init__(self, model_name: str):
        if not model_name or not isinstance(model_name, str):
            raise ValueError(
                "LocalCrossEncoderReranker requires an explicit model_name — "
                "no silent default. Configure advanced_config.cross_encoder_model."
            )
        self.model_name = model_name
        self.tokenizer = None
        self.model = None
        self._load_lock = threading.Lock()
        # Serialize inference across threads — the HuggingFace Fast tokenizer
        # (Rust, via `tokenizers`) is not thread-safe and breaks with
        # "Already borrowed" when multiple threads call tokenize on the same
        # instance. It happens with -c>1 in the QA harness.
        # GPU kernels would serialize anyway; the lock just makes it explicit.
        self._infer_lock = threading.Lock()
        # Device is decided in _ensure_loaded (lazy), to reflect the real
        # VRAM state at load time — not on import.
        self.device: str = "cpu"

    def _ensure_loaded(self):
        if self.model is None:
            with self._load_lock:
                if self.model is None:
                    # Decide device NOW (not in __init__): reflects the actual
                    # GPU state at first use. If the local LLM has already taken the
                    # VRAM, falls back to CPU here; if it is released later,
                    # this instance is already "pinned" to this device (reused in
                    # subsequent requests). To force a new choice, the user
                    # restarts the process or invalidates the registry.
                    self.device = _select_device(self.model_name)

                    from transformers import (
                        AutoModelForSequenceClassification,
                        AutoTokenizer,
                    )

                    agent_logger.info(
                        f"[CrossEncoder:{self.model_name}] Loading (device={self.device})"
                    )
                    try:
                        self.tokenizer = AutoTokenizer.from_pretrained(self.model_name)
                        # Load directly on the target device + appropriate dtype.
                        # Before: from_pretrained() on CPU + .to("cuda") left
                        # some buffers/embeddings on CPU in models like
                        # bge-reranker-v2-m3 → error "tensors on different devices".
                        # device_map="cuda" uses Accelerate to move the model (parameters,
                        # buffers, position embeddings) consistently.
                        # FP16 on CUDA cuts VRAM in half — Turing (RTX 2080)
                        # has native FP16 Tensor Cores, so it runs faster and
                        # fits larger models (1B+) without OOM.
                        if self.device == "cuda":
                            try:
                                self.model = AutoModelForSequenceClassification.from_pretrained(
                                    self.model_name,
                                    device_map="cuda",
                                    dtype=torch.float16,
                                )
                            except (RuntimeError, torch.cuda.OutOfMemoryError) as gpu_err:
                                # OOM or device_map unavailable (accelerate
                                # missing) → explicit CPU fallback.
                                agent_logger.warning(
                                    f"[CrossEncoder:{self.model_name}] load CUDA "
                                    f"failed ({gpu_err}) → moving to CPU"
                                )
                                self.device = "cpu"
                                self.model = AutoModelForSequenceClassification.from_pretrained(
                                    self.model_name,
                                    dtype=torch.float32,
                                )
                        else:
                            self.model = AutoModelForSequenceClassification.from_pretrained(
                                self.model_name,
                                dtype=torch.float32,
                            )
                        self.model.eval()
                        # Effective model device (defensive): the first parameter
                        # sets the "real" device for the caller to move features to.
                        try:
                            _eff_dev = next(self.model.parameters()).device
                            self._effective_device = str(_eff_dev)
                        except StopIteration:
                            self._effective_device = self.device
                        agent_logger.info(
                            f"[CrossEncoder:{self.model_name}] ready on "
                            f"{self.device} (effective: {self._effective_device})."
                        )
                    except Exception as e:
                        # Reset state to allow a new attempt on the next request
                        self.tokenizer = None
                        self.model = None
                        agent_logger.error(f"[CrossEncoder:{self.model_name}] load failed: {e}")
                        raise

    def score_pairs(self, query: str, texts: list[str], batch_size: int = 64) -> list[float]:
        """Returns sigmoid probabilities for each (query, text).

        Used by DFS semantic pruning. The debug log includes the model.
        """
        if not texts:
            return []
        self._ensure_loaded()
        agent_logger.debug(f"[CrossEncoder:{self.model_name}] score_pairs n={len(texts)}")

        import math

        def _sigmoid(x: float) -> float:
            try:
                return 1 / (1 + math.exp(-x))
            except OverflowError:
                return 0.0 if x < 0 else 1.0

        out: list[float] = []
        with self._infer_lock:
            for start in range(0, len(texts), batch_size):
                chunk = texts[start : start + batch_size]
                pairs = [[query, t] for t in chunk]
                features = self.tokenizer(
                    pairs,
                    padding=True,
                    truncation=True,
                    return_tensors="pt",
                    max_length=512,
                )
                # Uses the model's EFFECTIVE device (resolved at load) — avoids
                # mismatch when bge/etc leaves CPU buffers even after .to().
                _dev = getattr(self, "_effective_device", self.device)
                if _dev != "cpu":
                    features = {k: v.to(_dev) for k, v in features.items()}
                with torch.no_grad():
                    logits = self.model(**features).logits.squeeze(-1)
                if _dev != "cpu":
                    logits = logits.cpu().float()
                scores = logits.tolist()
                if not isinstance(scores, list):
                    scores = [scores]
                out.extend(_sigmoid(s) for s in scores)
        return out

    def rerank_dicts(
        self,
        query: str,
        context_list: list[dict],
        content_key: str = "content",
        score_key: str = "score",
    ) -> list[dict]:
        """Score and sort `context_list` using this cross-encoder.

        Mutates items in `valid_items` (writes `score_key`). The log includes the model.
        """
        if not context_list:
            return []

        valid_items = [
            item
            for item in context_list
            if isinstance(item.get(content_key), str) and item.get(content_key).strip()
        ]
        if not valid_items:
            return context_list

        self._ensure_loaded()
        pairs = [[query, item[content_key]] for item in valid_items]
        with self._infer_lock:
            features = self.tokenizer(
                pairs, padding=True, truncation=True, return_tensors="pt", max_length=512
            )
            _dev = getattr(self, "_effective_device", self.device)
            if _dev != "cpu":
                features = {k: v.to(_dev) for k, v in features.items()}

            with torch.no_grad():
                logits = self.model(**features).logits.squeeze(-1)
            if _dev != "cpu":
                logits = logits.cpu().float()

            scores = logits.tolist()

        import math

        def sigmoid(x):
            try:
                return 1 / (1 + math.exp(-x))
            except OverflowError:
                return 0.0 if x < 0 else 1.0

        probs = [sigmoid(s) for s in (scores if isinstance(scores, list) else [scores])]

        for item, prob in zip(valid_items, probs, strict=False):
            item[score_key] = float(prob)

        if valid_items:
            top_item = max(zip(valid_items, probs, strict=False), key=lambda x: x[1])
            agent_logger.debug(
                f"[CrossEncoder:{self.model_name}] Re-ranked {len(valid_items)} items. "
                f"Best score: {top_item[1]:.4f} "
                f"('{top_item[0][content_key][:40]}...')"
            )

        return valid_items


# Registry of instances by model_name. One instance per model, reused
# across requests (tokenizer + weights load once).
_reranker_registry: dict[str, LocalCrossEncoderReranker] = {}
_registry_lock = threading.Lock()


def get_cross_encoder(model_name: str | None) -> LocalCrossEncoderReranker | None:
    """Returns the cross-encoder instance for `model_name` or None.

    - `None` or empty string → returns None (rerank disabled, WITHOUT fallback).
      Call sites should treat None as "skip rerank" and log the reason.
    - Valid string → creates/reuses the singleton for that model.

    This ensures traceability: no cross-encoder runs without the user having
    explicitly set which model to use.
    """
    if not model_name or not isinstance(model_name, str) or not model_name.strip():
        return None

    model_name = model_name.strip()
    with _registry_lock:
        inst = _reranker_registry.get(model_name)
        if inst is None:
            inst = LocalCrossEncoderReranker(model_name)
            _reranker_registry[model_name] = inst
            agent_logger.info(f"[CrossEncoder] Registered new cross-encoder: {model_name}")
        return inst

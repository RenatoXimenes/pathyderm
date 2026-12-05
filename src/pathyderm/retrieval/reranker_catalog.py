"""
Catalog of available cross-encoders.

Single source of truth for the models the UI shows in the dropdown. Each entry
has metadata (params, estimated RAM, language, notes) that the frontend uses for
tooltips and that the backend uses for the GPU vs CPU decision.

Add a model: just append here. Endpoint and UI follow automatically.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RerankerModelInfo:
    id: str  # HuggingFace model ID — canonical identifier
    name: str  # Readable name for the UI
    params_m: int  # parameters in millions
    ram_mb: int  # Approximate RAM to run (weights + overhead)
    multilingual: bool  # if it works well in PT-BR
    speed_tag: str  # "fast" | "medium" | "slow" (on CPU)
    notes: str  # short explanation for tooltip
    kind: str = "local"  # "local" (HuggingFace local) | "api" (DeepInfra/Cohere/Jina API)
    provider: str = ""  # API provider (e.g. "deepinfra", "cohere", "jina"). Empty if kind=local.

    def to_dict(self) -> dict:
        return asdict(self)


# Curated list — each model was checked on HuggingFace.
# Order: from the fastest (smallest) to the most accurate (largest).
CROSS_ENCODER_MODELS: list[RerankerModelInfo] = [
    RerankerModelInfo(
        id="cross-encoder/mmarco-mMiniLMv2-L6-H384-v1",
        name="mMARCO mMiniLMv2 L6 — multilingual (ultra-fast)",
        params_m=67,
        ram_mb=260,
        multilingual=True,
        speed_tag="fast",
        notes="Lightest option. Use when latency matters more than quality.",
    ),
    RerankerModelInfo(
        id="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
        name="mMARCO mMiniLMv2 L12 — multilingual (balanceado)",
        params_m=118,
        ram_mb=470,
        multilingual=True,
        speed_tag="fast",
        notes="Good general default. Native PT-BR, trained on mMS-MARCO.",
    ),
    RerankerModelInfo(
        id="jinaai/jina-reranker-v2-base-multilingual",
        name="Jina Reranker v2 base — multilingual",
        params_m=278,
        ram_mb=1100,
        multilingual=True,
        speed_tag="medium",
        notes="Great quality/speed balance. 100+ languages.",
    ),
    RerankerModelInfo(
        id="BAAI/bge-reranker-base",
        name="BGE Reranker base (English/bilingual)",
        params_m=278,
        ram_mb=1100,
        multilingual=False,
        speed_tag="medium",
        notes="Strong in English, acceptable in PT-BR.",
    ),
    RerankerModelInfo(
        id="BAAI/bge-reranker-v2-m3",
        name="BGE Reranker v2-m3 — SOTA multilingual",
        params_m=568,
        ram_mb=2300,
        multilingual=True,
        speed_tag="slow",
        notes="SOTA 2024 for multilingual reranking. Heavy on CPU; ideal with GPU.",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-0.6B",
        name="Qwen3 Reranker 0.6B — SOTA multilingual 2025",
        params_m=600,
        ram_mb=2400,
        multilingual=True,
        speed_tag="medium",
        notes="Same family as Qwen3-Reranker-4B (DeepInfra). SOTA 2025; consistent with the primary reranker, supports instruction-tuning.",
        kind="local",
    ),
    RerankerModelInfo(
        id="Alibaba-NLP/gte-multilingual-reranker-base",
        name="GTE Multilingual Reranker base — Alibaba",
        params_m=305,
        ram_mb=1300,
        multilingual=True,
        speed_tag="medium",
        notes="Alibaba GTE series. 70+ languages, trained with retrieval-aware contrastive learning. Solid in PT-BR.",
        kind="local",
    ),
    RerankerModelInfo(
        id="jinaai/jina-reranker-v3",
        name="Jina Reranker v3 — multilingual (2025 generation)",
        params_m=570,
        ram_mb=2300,
        multilingual=True,
        speed_tag="medium",
        notes="Successor to Jina v2-base. 100+ languages, long context, reported 5-10% improvement over v2.",
        kind="local",
    ),
    RerankerModelInfo(
        id="mixedbread-ai/mxbai-rerank-large-v1",
        name="MxBAI Rerank large v1 — high precision",
        params_m=435,
        ram_mb=1800,
        multilingual=True,
        speed_tag="medium",
        notes="MxBAI SOTA-class. Good on long queries, 32k context. Suited for dense RAG.",
        kind="local",
    ),
    RerankerModelInfo(
        id="BAAI/bge-reranker-v2-gemma",
        name="BGE Reranker v2-gemma — Gemma 2B base (high-end)",
        params_m=2500,
        ram_mb=10000,
        multilingual=True,
        speed_tag="slow",
        notes="Highest precision among the local models. Based on Gemma 2B. Heavy but excellent in PT-BR. Requires ~10GB VRAM.",
        kind="local",
    ),
    RerankerModelInfo(
        id="nvidia/llama-nemotron-rerank-1b-v2",
        name="NVIDIA Llama-Nemotron Rerank 1B v2 (top tier)",
        params_m=1000,
        ram_mb=4000,
        multilingual=True,
        speed_tag="medium",
        notes="Llama-Nemotron 1B fine-tuned for reranking. Top scores on 2025 RerankQA benchmarks. Multilingual.",
        kind="local",
    ),
    # ── Reasoning-augmented rerankers (SOTA 2025/2026 on BRIGHT/R2MED) ──
    RerankerModelInfo(
        id="liuwenhan/reasonrank-7B",
        name="ReasonRank 7B — reasoning rerank (SOTA 2025)",
        params_m=7000,
        ram_mb=14000,  # FP16, or about 5 GB with 4-bit AWQ
        multilingual=True,
        speed_tag="medium",
        notes="Reasoning-augmented rerank (Qwen2.5-7B + SFT/RL). SOTA 2025 on BRIGHT (40.8 NDCG@10). Thinks before scoring — good for multi-hop queries. Use AWQ 4-bit on GPUs <12GB.",
        kind="local",
    ),
    RerankerModelInfo(
        id="liuwenhan/reasonrank-32B",
        name="ReasonRank 32B — top SOTA reasoning rerank",
        params_m=32000,
        ram_mb=64000,  # FP16; AWQ ~18GB
        multilingual=True,
        speed_tag="slow",
        notes="ReasonRank 32B. Top result on BRIGHT/R2MED. Requires ≥40GB VRAM in FP16, ~18GB in AWQ 4-bit. Use GGUF for llama.cpp on smaller hardware.",
        kind="local",
    ),
    RerankerModelInfo(
        id="mradermacher/reasonrank-32B-GGUF",
        name="ReasonRank 32B — GGUF (llama.cpp)",
        params_m=32000,
        ram_mb=20000,  # Q4_K_M ~18-20GB
        multilingual=True,
        speed_tag="slow",
        notes="GGUF quantization of ReasonRank-32B. Runs on llama.cpp with 16-20GB VRAM (Q4_K_M). Not compatible with native transformers — requires a llama.cpp adapter.",
        kind="local",
    ),
    RerankerModelInfo(
        id="nvidia/llama-3.2-nv-rerankqa-1b-v2",
        name="NVIDIA Llama 3.2 NV-RerankQA 1B v2",
        params_m=1000,
        ram_mb=4000,
        multilingual=False,
        speed_tag="medium",
        notes="NVIDIA Llama-3.2 fine-tuned for RerankQA. Strong in English; PT-BR works via cross-lingual transfer.",
        kind="local",
    ),
    # ──────────────────────────────────────────────────────────────────────
    # API rerankers (cloud) — no weights to download, scale with concurrency.
    # ──────────────────────────────────────────────────────────────────────
    RerankerModelInfo(
        id="custom-api-reranker",
        name="Custom API Reranker — OpenAI/llama.cpp compatible",
        params_m=0,
        ram_mb=0,
        multilingual=True,
        speed_tag="custom",
        notes="Uses the Reranker profile configured in Custom Protocol (Base URL, Model Name and API key). Compatible with /v1/rerank endpoints such as llama.cpp --reranking.",
        kind="api",
        provider="custom",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-0.6B",
        name="Qwen3 Reranker 0.6B — DeepInfra",
        params_m=600,
        ram_mb=0,
        multilingual=True,
        speed_tag="fast",
        notes="DeepInfra API. Smaller version of the Qwen3-Reranker family. Lower latency, lower cost.",
        kind="api",
        provider="deepinfra",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-4B",
        name="Qwen3 Reranker 4B — DeepInfra (SOTA 2025)",
        params_m=4000,
        ram_mb=0,
        multilingual=True,
        speed_tag="fast",
        notes="DeepInfra API. SOTA 2025 multilingual, 32k context. Cost ~$0.001/1k chunks. Default primary reranker.",
        kind="api",
        provider="deepinfra",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-8B",
        name="Qwen3 Reranker 8B — DeepInfra",
        params_m=8000,
        ram_mb=0,
        multilingual=True,
        speed_tag="medium",
        notes="DeepInfra API. Larger version of Qwen3-Reranker — more precision, ~2x latency vs 4B.",
        kind="api",
        provider="deepinfra",
    ),
    RerankerModelInfo(
        id="nvidia/llama-nemotron-rerank-vl-1b-v2",
        name="NVIDIA Llama-Nemotron Rerank VL 1B v2 — DeepInfra",
        params_m=1000,
        ram_mb=0,
        multilingual=True,
        speed_tag="fast",
        notes="DeepInfra API. Vision-language variant (text + images). Useful for docs with diagrams. ~1B params.",
        kind="api",
        provider="deepinfra",
    ),
]


# Map id → info for quick lookup
_BY_ID: dict[str, RerankerModelInfo] = {m.id: m for m in CROSS_ENCODER_MODELS}


def get_reranker_info(model_id: str) -> RerankerModelInfo | None:
    """Catalog lookup. None if the id is not cataloged (does not block
    execution — models outside the catalog still run, just without metadata)."""
    return _BY_ID.get(model_id)


def list_reranker_models(kind: str | None = None) -> list[dict]:
    """Serializable list for the UI. Filter by kind ('local' | 'api') if given."""
    if kind is None:
        return [m.to_dict() for m in CROSS_ENCODER_MODELS]
    return [m.to_dict() for m in CROSS_ENCODER_MODELS if m.kind == kind]

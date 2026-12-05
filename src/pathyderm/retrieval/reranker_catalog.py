"""
Catalog of available cross-encoders.

Unique source of truth for models that UI shows in dropdown. Each entry
has methadata (params, estimated RAM, language, notes) that the frontend uses for
tooltip and that the backend uses for GPU vs CPU decision.

Add a template: just append here. Endpoint and UI follow automatically.
"""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class RerankerModelInfo:
    id: str  # HuggingFace model ID — canonical identifier
    name: str  # Legible name for UI
    params_m: int  # parameters in millions
    ram_mb: int  # Approximate RAM to rotate (weights + overhead)
    multilingual: bool  # if it works well in PT-BR
    speed_tag: str  # "fast" . . "medium" . "slow" (in CPU)
    notes: str  # short explanation for tooltip
    kind: str = "local"  # "local" (HuggingFace local) | "api" (DeepInfra/Cohere/Jina API)
    provider: str = ""  # provider da API (ex: "deepinfra", "cohere", "jina"). Vazio se kind=local.

    def to_dict(self) -> dict:
        return asdict(self)


# Cured list — each model was checked in HuggingFace.
# Order: from the fastest (lower) to the most accurate (largest).
CROSS_ENCODER_MODELS: list[RerankerModelInfo] = [
    RerankerModelInfo(
        id="cross-encoder/mmarco-mMiniLMv2-L6-H384-v1",
        name="mMARCO mMiniLMv2 L6 — multilingual (ultra-rápido)",
        params_m=67,
        ram_mb=260,
        multilingual=True,
        speed_tag="rápido",
        notes="Opção mais leve. Use quando latência importa mais que qualidade.",
    ),
    RerankerModelInfo(
        id="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
        name="mMARCO mMiniLMv2 L12 — multilingual (balanceado)",
        params_m=118,
        ram_mb=470,
        multilingual=True,
        speed_tag="rápido",
        notes="Bom default geral. PT-BR nativo, treinado em mMS-MARCO.",
    ),
    RerankerModelInfo(
        id="jinaai/jina-reranker-v2-base-multilingual",
        name="Jina Reranker v2 base — multilingual",
        params_m=278,
        ram_mb=1100,
        multilingual=True,
        speed_tag="médio",
        notes="Ótimo equilíbrio qualidade/velocidade. 100+ idiomas.",
    ),
    RerankerModelInfo(
        id="BAAI/bge-reranker-base",
        name="BGE Reranker base (inglês/bilíngue)",
        params_m=278,
        ram_mb=1100,
        multilingual=False,
        speed_tag="médio",
        notes="Forte em inglês, aceitável em PT-BR.",
    ),
    RerankerModelInfo(
        id="BAAI/bge-reranker-v2-m3",
        name="BGE Reranker v2-m3 — SOTA multilingual",
        params_m=568,
        ram_mb=2300,
        multilingual=True,
        speed_tag="lento",
        notes="SOTA 2024 para reranking multilingual. Pesado em CPU; ideal com GPU.",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-0.6B",
        name="Qwen3 Reranker 0.6B — SOTA multilingual 2025",
        params_m=600,
        ram_mb=2400,
        multilingual=True,
        speed_tag="médio",
        notes="Mesma família do Qwen3-Reranker-4B (DeepInfra). SOTA 2025; consistente com o reranker primário, suporta instruction-tuning.",
        kind="local",
    ),
    RerankerModelInfo(
        id="Alibaba-NLP/gte-multilingual-reranker-base",
        name="GTE Multilingual Reranker base — Alibaba",
        params_m=305,
        ram_mb=1300,
        multilingual=True,
        speed_tag="médio",
        notes="GTE série da Alibaba. 70+ idiomas, treinado em retrieval-aware contrastive. Sólido em PT-BR.",
        kind="local",
    ),
    RerankerModelInfo(
        id="jinaai/jina-reranker-v3",
        name="Jina Reranker v3 — multilingual (geração 2025)",
        params_m=570,
        ram_mb=2300,
        multilingual=True,
        speed_tag="médio",
        notes="Sucessor do Jina v2-base. 100+ idiomas, contexto longo, melhoria reportada de 5-10% sobre v2.",
        kind="local",
    ),
    RerankerModelInfo(
        id="mixedbread-ai/mxbai-rerank-large-v1",
        name="MxBAI Rerank large v1 — alta precisão",
        params_m=435,
        ram_mb=1800,
        multilingual=True,
        speed_tag="médio",
        notes="MxBAI SOTA-class. Bom em queries longas, 32k contexto. Apto pra RAG denso.",
        kind="local",
    ),
    RerankerModelInfo(
        id="BAAI/bge-reranker-v2-gemma",
        name="BGE Reranker v2-gemma — Gemma 2B base (alto nível)",
        params_m=2500,
        ram_mb=10000,
        multilingual=True,
        speed_tag="lento",
        notes="Maior precisão entre os locais. Baseado no Gemma 2B. Pesado mas excelente em PT-BR. Requer ~10GB VRAM.",
        kind="local",
    ),
    RerankerModelInfo(
        id="nvidia/llama-nemotron-rerank-1b-v2",
        name="NVIDIA Llama-Nemotron Rerank 1B v2 (top tier)",
        params_m=1000,
        ram_mb=4000,
        multilingual=True,
        speed_tag="médio",
        notes="Llama-Nemotron 1B fine-tuned pra rerank. Top scores em RerankQA benchmarks 2025. Multilingual.",
        kind="local",
    ),
    # ── Reasoning-augmented rerankers (SOTA 2025/2026 em BRIGHT/R2MED) ──
    RerankerModelInfo(
        id="liuwenhan/reasonrank-7B",
        name="ReasonRank 7B — reasoning rerank (SOTA 2025)",
        params_m=7000,
        ram_mb=14000,  # FP16, or about 5 GB with 4-bit AWQ
        multilingual=True,
        speed_tag="médio",
        notes="Reasoning-augmented rerank (Qwen2.5-7B + SFT/RL). SOTA 2025 em BRIGHT (40.8 NDCG@10). Pensa antes de pontuar — bom pra queries multi-hop. Use AWQ 4-bit em GPUs <12GB.",
        kind="local",
    ),
    RerankerModelInfo(
        id="liuwenhan/reasonrank-32B",
        name="ReasonRank 32B — top SOTA reasoning rerank",
        params_m=32000,
        ram_mb=64000,  # FP16; AWQ ~18GB
        multilingual=True,
        speed_tag="lento",
        notes="ReasonRank 32B. Top resultado em BRIGHT/R2MED. Requer ≥40GB VRAM em FP16, ~18GB em AWQ 4-bit. Use GGUF p/ llama.cpp em hardware menor.",
        kind="local",
    ),
    RerankerModelInfo(
        id="mradermacher/reasonrank-32B-GGUF",
        name="ReasonRank 32B — GGUF (llama.cpp)",
        params_m=32000,
        ram_mb=20000,  # Q4_K_M ~18-20GB
        multilingual=True,
        speed_tag="lento",
        notes="Quantização GGUF do ReasonRank-32B. Roda em llama.cpp com 16-20GB VRAM (Q4_K_M). Não compatível com transformers nativo — requer adapter llama.cpp.",
        kind="local",
    ),
    RerankerModelInfo(
        id="nvidia/llama-3.2-nv-rerankqa-1b-v2",
        name="NVIDIA Llama 3.2 NV-RerankQA 1B v2",
        params_m=1000,
        ram_mb=4000,
        multilingual=False,
        speed_tag="médio",
        notes="NVIDIA Llama-3.2 fine-tuned para RerankQA. Forte em inglês; PT-BR funcional via cross-lingual transfer.",
        kind="local",
    ),
    # ──────────────────────────────────────────────────────────────────────
    # API rerankers (cloud) — do not lower weights, scale by competition.
    # ──────────────────────────────────────────────────────────────────────
    RerankerModelInfo(
        id="custom-api-reranker",
        name="Custom API Reranker — OpenAI/llama.cpp compatible",
        params_m=0,
        ram_mb=0,
        multilingual=True,
        speed_tag="custom",
        notes="Usa o perfil Reranker configurado em Custom Protocol (Base URL, Model Name e API key). Compatível com endpoints /v1/rerank como llama.cpp --reranking.",
        kind="api",
        provider="custom",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-0.6B",
        name="Qwen3 Reranker 0.6B — DeepInfra",
        params_m=600,
        ram_mb=0,
        multilingual=True,
        speed_tag="rápido",
        notes="API DeepInfra. Versão menor da família Qwen3-Reranker. Latência mais baixa, custo menor.",
        kind="api",
        provider="deepinfra",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-4B",
        name="Qwen3 Reranker 4B — DeepInfra (SOTA 2025)",
        params_m=4000,
        ram_mb=0,
        multilingual=True,
        speed_tag="rápido",
        notes="API DeepInfra. SOTA 2025 multilingual, 32k contexto. Custo ~$0.001/1k chunks. Default do reranker primário.",
        kind="api",
        provider="deepinfra",
    ),
    RerankerModelInfo(
        id="Qwen/Qwen3-Reranker-8B",
        name="Qwen3 Reranker 8B — DeepInfra",
        params_m=8000,
        ram_mb=0,
        multilingual=True,
        speed_tag="médio",
        notes="API DeepInfra. Versão maior do Qwen3-Reranker — mais precisão, ~2x latência vs 4B.",
        kind="api",
        provider="deepinfra",
    ),
    RerankerModelInfo(
        id="nvidia/llama-nemotron-rerank-vl-1b-v2",
        name="NVIDIA Llama-Nemotron Rerank VL 1B v2 — DeepInfra",
        params_m=1000,
        ram_mb=0,
        multilingual=True,
        speed_tag="rápido",
        notes="API DeepInfra. Variante vision-language (texto + imagens). Útil pra docs com diagramas. ~1B params.",
        kind="api",
        provider="deepinfra",
    ),
]


# Map id → info for quick lookup
_BY_ID: dict[str, RerankerModelInfo] = {m.id: m for m in CROSS_ENCODER_MODELS}


def get_reranker_info(model_id: str) -> RerankerModelInfo | None:
    """Catalog lookup. None if id is not cataloged (does not block)
    Execution — models outside the catalogue still run, only no metadata."""
    return _BY_ID.get(model_id)


def list_reranker_models(kind: str | None = None) -> list[dict]:
    """Serial list for UI. Filter by kind ('local'"""
    if kind is None:
        return [m.to_dict() for m in CROSS_ENCODER_MODELS]
    return [m.to_dict() for m in CROSS_ENCODER_MODELS if m.kind == kind]

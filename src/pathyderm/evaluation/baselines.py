"""
Published baseline scores from SOTA papers for side-by-side comparison.

Sources:
  - PRISM (arXiv:2510.14278, Tables 1–4)
  - IRCoT (Trivedi et al., 2023)
  - DSP (Khattab et al., 2022)
  - SetR-CoT (Lee et al., 2025)

All values are percentages (0–100). None = not reported in paper.
"""

from __future__ import annotations

PUBLISHED_BASELINES: dict[str, dict[str, dict[str, float | None]]] = {
    # ──────────────────────────────────────────────────────────────
    "hotpotqa": {
        "OneR (BM25)": {
            "precision": None,
            "recall": 61.5,
            "em": None,
            "f1": 50.7,
        },
        "IRCoT (Trivedi 2023)": {
            "precision": None,
            "recall": 72.8,
            "em": 49.3,
            "f1": 60.7,
        },
        "DSP (Khattab 2022)": {
            "precision": None,
            "recall": None,
            "em": 51.4,
            "f1": 62.9,
        },
        "DecomP (Khot 2023)": {
            "precision": None,
            "recall": None,
            "em": None,
            "f1": 53.5,
        },
        "RankGPT (Sun 2023)": {
            "precision": None,
            "recall": None,
            "em": 34.61,
            "f1": 35.26,
        },
        "SETR-CoT & IRI (Lee 2025)": {
            "precision": None,
            "recall": None,
            "em": 39.16,
            "f1": 40.49,
        },
        "PRISM GPT-4o": {
            "precision": 83.02,
            "recall": 90.90,
            "em": 54.20,
            "f1": 66.96,
        },
        "PRISM Gemini-Flash-Lite": {
            "precision": 87.24,
            "recall": 93.46,
            "em": 56.93,
            "f1": 70.37,
        },
        "PRISM DeepSeek": {
            "precision": 79.46,
            "recall": 95.88,
            "em": 57.60,
            "f1": 70.62,
        },
        "Full Context (no retrieval)": {
            "precision": None,
            "recall": None,
            "em": 44.18,
            "f1": 58.28,
        },
        "Oracle Context": {
            "precision": None,
            "recall": None,
            "em": 64.80,
            "f1": 77.83,
        },
    },
    # ──────────────────────────────────────────────────────────────
    "twowiki": {
        "OneR (BM25)": {
            "precision": None,
            "recall": 68.1,
            "em": None,
            "f1": 46.4,
        },
        "IRCoT (Trivedi 2023)": {
            "precision": None,
            "recall": 90.7,
            "em": 57.7,
            "f1": 68.0,
        },
        "DecomP (Khot 2023)": {
            "precision": None,
            "recall": None,
            "em": None,
            "f1": 70.8,
        },
        "SETR-CoT & IRI (Lee 2025)": {
            "precision": None,
            "recall": None,
            "em": 35.68,
            "f1": 31.09,
        },
        "PRISM GPT-4o": {
            "precision": 90.97,
            "recall": 91.07,
            "em": 48.60,
            "f1": 56.97,
        },
        "PRISM Gemini-Flash-Lite": {
            "precision": 93.73,
            "recall": 95.19,
            "em": 47.65,
            "f1": 55.58,
        },
        "PRISM DeepSeek": {
            "precision": 93.01,
            "recall": 97.38,
            "em": 43.39,
            "f1": 54.75,
        },
        "Full Context (no retrieval)": {
            "precision": None,
            "recall": None,
            "em": 43.20,
            "f1": 52.11,
        },
        "Oracle Context": {
            "precision": None,
            "recall": None,
            "em": 61.40,
            "f1": 71.10,
        },
    },
    # ──────────────────────────────────────────────────────────────
    "musique": {
        "OneR (BM25)": {
            "precision": None,
            "recall": 44.6,
            "em": None,
            "f1": 20.4,
        },
        "IRCoT (Trivedi 2023)": {
            "precision": None,
            "recall": 57.1,
            "em": 26.5,
            "f1": 36.5,
        },
        "DecomP (Khot 2023)": {
            "precision": None,
            "recall": None,
            "em": None,
            "f1": 30.9,
        },
        "SETR-CoT & IRI (Lee 2025)": {
            "precision": None,
            "recall": None,
            "em": 12.33,
            "f1": 16.91,
        },
        "PRISM GPT-4o": {
            "precision": 47.46,
            "recall": 83.17,
            "em": 31.17,
            "f1": 41.78,
        },
        "PRISM Gemini-Flash-Lite": {
            "precision": 63.06,
            "recall": 83.74,
            "em": 36.64,
            "f1": 44.52,
        },
        "PRISM DeepSeek": {
            "precision": 67.11,
            "recall": 89.38,
            "em": 31.93,
            "f1": 42.45,
        },
        "Full Context (no retrieval)": {
            "precision": None,
            "recall": None,
            "em": 19.77,
            "f1": 29.42,
        },
        "Oracle Context": {
            "precision": None,
            "recall": None,
            "em": 38.78,
            "f1": 50.89,
        },
    },
    # ──────────────────────────────────────────────────────────────
    "multihoprag": {
        "BM25 (Robertson 2009)": {
            "precision": 11.09,
            "recall": 24.13,
            "em": None,
            "f1": None,
        },
        "bge-large-en-v1.5": {
            "precision": 16.12,
            "recall": 32.32,
            "em": None,
            "f1": None,
        },
        "RankGPT GPT-4o (Sun 2023)": {
            "precision": 17.99,
            "recall": 36.01,
            "em": None,
            "f1": None,
        },
        "SETR-CoT & IRI (Lee 2025)": {
            "precision": 22.68,
            "recall": 36.69,
            "em": None,
            "f1": None,
        },
        "PRISM (agentic)": {
            "precision": 24.74,
            "recall": 40.64,
            "em": None,
            "f1": None,
        },
        "Full Context (no retrieval)": {
            "precision": None,
            "recall": None,
            "em": None,
            "f1": None,
            "accuracy": 44.37,
        },
        "Oracle Context": {
            "precision": None,
            "recall": None,
            "em": None,
            "f1": None,
            "accuracy": 57.04,
        },
        "PRISM + QA Agent": {
            "precision": None,
            "recall": None,
            "em": None,
            "f1": None,
            "accuracy": 49.16,
        },
    },
}


def get_baselines(dataset_key: str) -> dict[str, dict[str, float | None]]:
    """Return baseline dict for a dataset key, or empty dict."""
    return PUBLISHED_BASELINES.get(dataset_key.lower().replace("-", "").replace("_", ""), {})

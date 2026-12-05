"""
Loader for UltraDomain datasets (Legal, History, Biology, Mix, etc).
Used for LLM-as-a-judge benchmarks reproducing LightRAG/PathRAG.
"""

import json
from pathlib import Path

from .schema import BenchmarkSample, Passage


def load_ultradomain(domain: str, limit: int | None = None) -> list[BenchmarkSample]:
    """Load UltraDomain questions from the JSONL files.

    Args:
        domain: dataset name (e.g. 'history', 'biology', 'legal')
        limit: Max samples to load

    Returns:
        List of BenchmarkSample objects.
    """
    base_dir = Path(__file__).resolve().parents[3] / "benchmark" / "academic" / "ultradomain"
    jsonl_path = base_dir / f"{domain}.jsonl"

    if not jsonl_path.exists():
        raise FileNotFoundError(
            f"UltraDomain dataset '{domain}' not found at {jsonl_path}. Please run extraction script first."
        )

    samples = []

    with open(jsonl_path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            if limit and len(samples) >= limit:
                break

            data = json.loads(line)

            # Extract basic info
            question = data.get("input", "")
            answers = data.get("answers", [])
            gold_answer = answers[0] if answers else ""

            ctx_text = data.get("context", "")
            ctx_id = data.get("context_id", data.get("_id", f"doc_{i}"))

            # Create a single passage representing the entire document
            # UltraDomain evaluates reading comprehension over long documents
            passage = Passage(id=ctx_id, title=ctx_id, text=ctx_text)

            sample = BenchmarkSample(
                id=f"{domain}_{i}",
                question=question,
                answer=gold_answer,
                passages=[passage],
                gold_passage_ids={ctx_id},
                metadata={"domain": domain},
            )
            samples.append(sample)

    return samples

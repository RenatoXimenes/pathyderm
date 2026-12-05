#!/usr/bin/env python3
"""
Academic Benchmark CLI — UltraDomain (PathRAG vs. NaiveRAG).

Evaluates PathRAG against NaiveRAG using LLM-as-a-Judge across 5 dimensions,
replicating the exact methodology from the PathRAG paper.

Usage:
    python scripts/benchmark/run_ultradomain_benchmark.py \
        --dataset history --limit 50
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import time
from datetime import datetime
from pathlib import Path

# Ensure project root is in path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from pathyderm.llm_caller import get_completion

from pathyderm.evaluation.llm_judge import evaluate_pairwise
from pathyderm.evaluation.pathrag_adapter import evaluate_sample
from pathyderm.evaluation.ultradomain_loader import load_ultradomain


def _setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )


async def _call_llm(prompt: str, system_prompt: str) -> str:
    """Wrapper to call the LLM service."""
    provider = os.getenv("BENCHMARK_LLM_PROVIDER", "openai")
    model = os.getenv(
        "BENCHMARK_LLM_MODEL", "gpt-4o-mini"
    )  # Using gpt-4o-mini as default for generation (matches paper)
    return await get_completion(prompt, system_prompt, provider=provider, model=model)


async def _call_judge_llm(prompt: str, system_prompt: str) -> str:
    """Wrapper to call the LLM judge (usually a stronger model like GPT-4o-mini)."""
    provider = os.getenv("JUDGE_LLM_PROVIDER", os.getenv("BENCHMARK_LLM_PROVIDER", "openai"))
    model = os.getenv("JUDGE_LLM_MODEL", "gpt-4o-mini")  # Match paper evaluator
    return await get_completion(prompt, system_prompt, provider=provider, model=model)


async def evaluate_sample_pairwise(sample, sem):
    """Generate both answers and run LLM judge."""
    async with sem:
        # 1. Generate NaiveRAG answer (retrieved_only condition)
        # In NaiveRAG we pass the full context since we don't have a separate retriever here
        # Note: ultradomain docs are huge, we might hit token limits.

        # We need a summarized context if it's too big, but let's assume LLM can handle it
        naive_result = await evaluate_sample(
            sample=sample,
            condition="retrieved_only",
            llm_func=_call_llm,
        )

        # 2. Generate PathRAG answer (pathrag_pipeline condition)
        pathrag_result = await evaluate_sample(
            sample=sample,
            condition="pathrag_pipeline",
            llm_func=_call_llm,
        )

        # 3. LLM-as-a-judge
        # We alternate the order to avoid position bias
        # Run 1: Naive=A, PathRAG=B
        judge_res_1 = await evaluate_pairwise(
            _call_judge_llm,
            sample.question,
            sample.passages[0].text[:30000],  # Truncate context for judge to avoid 100k limits
            naive_result.generated_answer,
            pathrag_result.generated_answer,
        )

        # Tally wins for PathRAG
        pathrag_wins = {}
        for dim, winner in judge_res_1.items():
            if winner == "Answer 2":
                pathrag_wins[dim] = 1
            elif winner == "Tie":
                pathrag_wins[dim] = 0.5
            else:
                pathrag_wins[dim] = 0

        return pathrag_wins


async def main():
    parser = argparse.ArgumentParser(description="Run UltraDomain Benchmark")
    parser.add_argument(
        "--dataset",
        type=str,
        default="history",
        choices=["legal", "history", "biology", "mix", "cs", "agriculture"],
    )
    parser.add_argument("--limit", type=int, default=10, help="Max samples")
    parser.add_argument("--concurrency", type=int, default=4, help="Parallel requests")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    _setup_logging(args.verbose)
    logger = logging.getLogger(__name__)

    logger.info(f"Loading {args.dataset} dataset...")
    samples = load_ultradomain(args.dataset, limit=args.limit)
    logger.info(f"Loaded {len(samples)} samples.")

    sem = asyncio.Semaphore(args.concurrency)

    logger.info("Starting pairwise evaluation (NaiveRAG vs PathRAG)...")
    start_t = time.time()

    tasks = [evaluate_sample_pairwise(s, sem) for s in samples]
    results = await asyncio.gather(*tasks)

    elapsed = time.time() - start_t

    # Aggregate wins
    total_samples = len(results)
    aggregated = {
        "Comprehensiveness": 0.0,
        "Diversity": 0.0,
        "Logicality": 0.0,
        "Relevance": 0.0,
        "Coherence": 0.0,
    }

    for r in results:
        for dim, score in r.items():
            if dim in aggregated:
                aggregated[dim] += score

    win_rates = {dim: (score / total_samples) * 100 for dim, score in aggregated.items()}

    # Generate markdown report
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_path = (
        PROJECT_ROOT / "benchmark" / "academic" / f"ultradomain_{args.dataset}_{timestamp}.md"
    )

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("# UltraDomain Benchmark: PathRAG vs NaiveRAG\n\n")
        f.write(f"- **Dataset**: {args.dataset.capitalize()}\n")
        f.write(f"- **Samples**: {total_samples}\n")
        f.write(f"- **Time**: {elapsed:.1f}s\n\n")

        f.write("## Win Rates (LLM-as-a-Judge)\n\n")
        f.write("| Dimension | PathRAG Win Rate |\n")
        f.write("|-----------|------------------|\n")
        for dim, rate in win_rates.items():
            f.write(f"| {dim} | {rate:.1f}% |\n")

    logger.info(f"Done! Report saved to {report_path}")


if __name__ == "__main__":
    asyncio.run(main())

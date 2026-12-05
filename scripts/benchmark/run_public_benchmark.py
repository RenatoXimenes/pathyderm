#!/usr/bin/env python3
"""
Academic Benchmark CLI — PathRAG vs. SOTA.

Evaluates PathRAG against published multi-hop QA benchmarks using the
exact same datasets and metrics from the academic literature.

Usage:
    # HotpotQA, 100 samples, all conditions
    python scripts/benchmark/run_public_benchmark.py \
        --dataset hotpotqa --limit 100

    # MuSiQue, retrieved_only condition
    python scripts/benchmark/run_public_benchmark.py \
        --dataset musique --limit 50 --conditions retrieved_only

    # Multiple datasets
    python scripts/benchmark/run_public_benchmark.py \
        --dataset hotpotqa,musique --limit 200

Environment variables:
    BENCHMARK_LLM_PROVIDER  - LLM provider (openai, deepseek, gemini, deepinfra)
    BENCHMARK_LLM_MODEL     - Model name (gpt-4o, deepseek-chat, etc.)
    BENCHMARK_API_KEY       - API key for the provider
    BENCHMARK_BASE_URL      - Custom base URL (for local/custom models)
    BENCHMARK_CONCURRENCY   - Max parallel evaluations (default: 4)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import time
from pathlib import Path

# Ensure project root is in path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT / "src"))


def _setup_logging(verbose: bool = False):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)-7s | %(message)s",
        datefmt="%H:%M:%S",
    )


def _build_llm_func(provider: str, model: str, api_key: str, base_url: str = ""):
    """Build an async LLM function compatible with the benchmark adapter."""

    async def _call_llm(prompt: str, system_prompt: str = "", **kwargs) -> str:
        from pathyderm.llm import openai_complete_if_cache

        provider_urls = {
            "openai": "https://api.openai.com/v1",
            "deepseek": "https://api.deepseek.com",
            "deepinfra": "https://api.deepinfra.com/v1/openai",
            "openrouter": "https://openrouter.ai/api/v1",
            "mimo": "https://api.xiaomimimo.com/v1",
        }
        url = base_url or provider_urls.get(provider, "https://api.openai.com/v1")

        response = await openai_complete_if_cache(
            model=model,
            prompt=prompt,
            system_prompt=system_prompt,
            api_key=api_key,
            base_url=url,
            max_tokens=2048,
            temperature=0.0,
            extra_body={
                "chat_template_kwargs": {"enable_thinking": False},
            },
        )
        return response or ""

    return _call_llm


async def _progress(done: int, total: int, sample_id: str, condition: str):
    """Print live progress."""
    pct = done * 100 // total if total > 0 else 0
    bar_len = 30
    filled = bar_len * done // total if total > 0 else 0
    bar = "█" * filled + "░" * (bar_len - filled)
    print(
        f"\r  [{bar}] {done}/{total} ({pct}%) — {condition}",
        end="",
        flush=True,
    )
    if done == total:
        print()  # newline at end


async def main():
    parser = argparse.ArgumentParser(
        description="PathRAG Academic Benchmark — Compare against SOTA",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--dataset",
        required=True,
        help="Dataset name(s), comma-separated: hotpotqa,twowiki,musique,multihoprag",
    )
    parser.add_argument(
        "--split",
        default="validation",
        help="Dataset split (default: validation)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Max samples per dataset (0 = all, default: 100)",
    )
    parser.add_argument(
        "--offset",
        type=int,
        default=0,
        help="Skip first N samples",
    )
    parser.add_argument(
        "--conditions",
        default="full_context,retrieved_only,gold_only",
        help="Comma-separated conditions: full_context,retrieved_only,gold_only,pathrag_pipeline",
    )
    parser.add_argument(
        "--provider",
        default=os.environ.get("BENCHMARK_LLM_PROVIDER", "deepinfra"),
        help="LLM provider",
    )
    parser.add_argument(
        "--model",
        default=os.environ.get("BENCHMARK_LLM_MODEL", "Qwen/Qwen3-235B-A22B"),
        help="LLM model name",
    )
    parser.add_argument(
        "--api-key",
        default=os.environ.get("BENCHMARK_API_KEY", ""),
        help="API key (or set BENCHMARK_API_KEY env var)",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("BENCHMARK_BASE_URL", ""),
        help="Custom base URL for LLM API",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=int(os.environ.get("BENCHMARK_CONCURRENCY", "4")),
        help="Max parallel evaluations",
    )
    parser.add_argument(
        "--reranker-api-key",
        default=os.environ.get("DEEPINFRA_API_KEY", ""),
        help="API key for the reranker (default: DEEPINFRA_API_KEY)",
    )
    parser.add_argument(
        "--reranker-model",
        default="Qwen/Qwen3-Reranker-4B",
        help="Reranker model name (default: Qwen/Qwen3-Reranker-4B)",
    )
    parser.add_argument(
        "--reranker-base-url",
        default="",
        help="Custom base URL for reranker API (default: DeepInfra)",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Output path for the report (default: benchmark/reports/academic/<dataset>_<timestamp>.md)",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose logging",
    )

    args = parser.parse_args()
    _setup_logging(args.verbose)
    logger = logging.getLogger(__name__)

    datasets = [d.strip() for d in args.dataset.split(",") if d.strip()]
    conditions = [c.strip() for c in args.conditions.split(",") if c.strip()]

    if not args.api_key:
        # Try loading from .env
        env_path = PROJECT_ROOT / ".env"
        if env_path.exists():
            for line in env_path.read_text().splitlines():
                if line.startswith("BENCHMARK_API_KEY=") or (
                    line.startswith("DEEPINFRA_API_KEY=") and not args.api_key
                ):
                    args.api_key = line.split("=", 1)[1].strip().strip('"')

    if not args.api_key:
        logger.error("No API key provided. Set --api-key or BENCHMARK_API_KEY env var.")
        sys.exit(1)

    # Build LLM function
    llm_func = _build_llm_func(args.provider, args.model, args.api_key, args.base_url)

    # Build pipeline_config for pathrag_pipeline condition
    pipeline_config = None
    if "pathrag_pipeline" in conditions:
        # Load reranker API key from .env if not provided
        reranker_key = args.reranker_api_key
        if not reranker_key:
            env_path = PROJECT_ROOT / ".env"
            if env_path.exists():
                for line in env_path.read_text().splitlines():
                    if line.startswith("DEEPINFRA_API_KEY="):
                        reranker_key = line.split("=", 1)[1].strip().strip('"')
                        break
        pipeline_config = {
            "api_key": reranker_key or args.api_key,
            "api_reranker_enabled": True,
            "api_reranker_model": args.reranker_model,
            "api_reranker_base_url": args.reranker_base_url or None,
            "api_reranker_api_key": reranker_key or None,
            "rerank_chunks_enabled": True,
            "top_n_chunks": 5,
            "char_budget": 8000,
            "min_passages": 2,
            "max_passages": 4,
            "score_threshold": 0.01,
            "bridge_rescue": True,
            "comparison_entity_rescue": True,
        }

    print("=" * 70)
    print("  PathRAG Academic Benchmark")
    print("=" * 70)
    print(f"  Datasets:     {', '.join(datasets)}")
    print(f"  Conditions:   {', '.join(conditions)}")
    print(f"  Limit:        {args.limit or 'all'}")
    print(f"  Model:        {args.provider}:{args.model}")
    if pipeline_config:
        print(f"  Reranker:     {args.reranker_model}")
        print(f"  Bridge Rescue:      {pipeline_config.get('bridge_rescue', False)}")
        print(f"  Comparison Rescue:  {pipeline_config.get('comparison_entity_rescue', False)}")
    print(f"  Concurrency:  {args.concurrency}")
    print("=" * 70)
    print()

    from pathyderm.evaluation.report import generate_report
    from pathyderm.evaluation.runner import BenchmarkRunner

    output_dir = PROJECT_ROOT / "benchmark" / "reports" / "academic"
    output_dir.mkdir(parents=True, exist_ok=True)

    runner = BenchmarkRunner(
        llm_func=llm_func,
        llm_kwargs={},
        concurrency=args.concurrency,
        pipeline_config=pipeline_config,
        output_dir=str(output_dir),
    )

    for ds_name in datasets:
        print(f"\n{'─' * 50}")
        print(f"  Dataset: {ds_name}")
        print(f"{'─' * 50}\n")

        start_time = time.time()

        results = await runner.run(
            dataset_name=ds_name,
            split=args.split,
            limit=args.limit,
            offset=args.offset,
            conditions=conditions,
            progress_callback=_progress,
        )

        elapsed = time.time() - start_time

        # Generate report
        report = generate_report(
            results,
            dataset_name=ds_name,
            model_name=f"PathRAG ({args.model})",
            extra_info={
                "LLM Provider": args.provider,
                "LLM Model": args.model,
                "Limit": str(args.limit or "all"),
                "Concurrency": str(args.concurrency),
                "Total Time": f"{elapsed:.1f}s",
            },
        )

        # Print to terminal
        print()
        print(report)

        # Save to file

        if args.output:
            output_path = Path(args.output)
        else:
            timestamp = time.strftime("%Y%m%d_%H%M%S")
            output_path = output_dir / f"{ds_name}_{timestamp}.md"

        output_path.write_text(report, encoding="utf-8")
        print(f"\n📄 Report saved to: {output_path}")

    print("\n✅ All benchmarks complete.")


if __name__ == "__main__":
    asyncio.run(main())

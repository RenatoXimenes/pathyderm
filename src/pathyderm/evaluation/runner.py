"""
Benchmark runner — orchestrates dataset loading, evaluation, and aggregation.

Usage:
    runner = BenchmarkRunner(llm_func=my_llm, llm_kwargs={...})
    results = await runner.run("hotpotqa", limit=100, conditions=["retrieved_only"])
"""

from __future__ import annotations

import asyncio
import logging

from .pathrag_adapter import evaluate_sample
from .schema import AggregatedResult, BenchmarkSample, SampleResult

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────
# Dataset registry
# ─────────────────────────────────────────────────────────────────────

DATASET_LOADERS = {
    "hotpotqa": ("pathyderm.evaluation.adapters.hotpotqa", "load_hotpotqa"),
    "twowiki": ("pathyderm.evaluation.adapters.twowiki", "load_twowiki"),
    "musique": ("pathyderm.evaluation.adapters.musique", "load_musique"),
    "multihoprag": ("pathyderm.evaluation.adapters.multihoprag", "load_multihoprag"),
}

ALL_CONDITIONS = ("full_context", "retrieved_only", "gold_only", "pathrag_pipeline")


def load_dataset_samples(
    dataset_name: str,
    split: str = "validation",
    limit: int = 0,
    offset: int = 0,
    **kwargs,
) -> list[BenchmarkSample]:
    """Load samples from a named dataset."""
    key = dataset_name.lower().replace("-", "").replace("_", "")
    if key not in DATASET_LOADERS:
        raise ValueError(
            f"Unknown dataset '{dataset_name}'. Available: {list(DATASET_LOADERS.keys())}"
        )

    module_path, func_name = DATASET_LOADERS[key]
    import importlib

    mod = importlib.import_module(module_path)
    loader = getattr(mod, func_name)

    return loader(split=split, limit=limit, offset=offset, **kwargs)


# ─────────────────────────────────────────────────────────────────────
# Aggregation
# ─────────────────────────────────────────────────────────────────────


def aggregate_results(
    results: list[SampleResult],
    dataset: str,
    condition: str,
) -> AggregatedResult:
    """Average metrics over a list of SampleResult."""
    n = len(results)
    if n == 0:
        return AggregatedResult(dataset=dataset, condition=condition)

    agg = AggregatedResult(
        dataset=dataset,
        condition=condition,
        num_samples=n,
        em=sum(r.em for r in results) / n * 100,
        f1=sum(r.f1 for r in results) / n * 100,
        ans_precision=sum(r.ans_precision for r in results) / n * 100,
        ans_recall=sum(r.ans_recall for r in results) / n * 100,
        passage_precision=sum(r.passage_precision for r in results) / n * 100,
        passage_recall=sum(r.passage_recall for r in results) / n * 100,
        passage_f1=sum(r.passage_f1 for r in results) / n * 100,
        avg_num_retrieved=sum(r.num_retrieved for r in results) / n,
        sp_em=sum(r.sp_em for r in results) / n * 100,
        sp_f1=sum(r.sp_f1 for r in results) / n * 100,
        sp_precision=sum(r.sp_precision for r in results) / n * 100,
        sp_recall=sum(r.sp_recall for r in results) / n * 100,
        joint_em=sum(r.joint_em for r in results) / n * 100,
        joint_f1=sum(r.joint_f1 for r in results) / n * 100,
        avg_elapsed_ms=sum(r.elapsed_ms for r in results) / n,
        total_elapsed_s=sum(r.elapsed_ms for r in results) / 1000,
    )
    return agg


# ─────────────────────────────────────────────────────────────────────
# Runner
# ─────────────────────────────────────────────────────────────────────


class BenchmarkRunner:
    """Orchestrates the full benchmark evaluation pipeline."""

    def __init__(
        self,
        llm_func,
        llm_kwargs: dict | None = None,
        concurrency: int = 4,
        pipeline_config: dict | None = None,
        output_dir: str | None = None,
    ):
        self.llm_func = llm_func
        self.llm_kwargs = llm_kwargs or {}
        self.concurrency = concurrency
        self.pipeline_config = pipeline_config
        self.output_dir = output_dir

    async def run(
        self,
        dataset_name: str,
        split: str = "validation",
        limit: int = 0,
        offset: int = 0,
        conditions: list[str] | None = None,
        progress_callback=None,
        **loader_kwargs,
    ) -> dict[str, AggregatedResult]:
        """Run the benchmark end-to-end.

        Args:
            dataset_name: One of 'hotpotqa', 'twowiki', 'musique', 'multihoprag'.
            split: Dataset split.
            limit: Max samples. 0 = all.
            offset: Skip first N.
            conditions: List of conditions to test. Default = all three.
            progress_callback: Optional async fn(done, total, sample_id, condition).
            **loader_kwargs: Extra args for the dataset loader.

        Returns:
            Dict mapping condition name → AggregatedResult.
        """
        conditions = conditions or list(ALL_CONDITIONS)

        # 1. Load dataset
        logger.info(f"Loading {dataset_name} (split={split}, limit={limit})...")
        samples = load_dataset_samples(
            dataset_name, split=split, limit=limit, offset=offset, **loader_kwargs
        )
        logger.info(f"Loaded {len(samples)} samples from {dataset_name}")

        # 2. Run each condition
        all_aggregated: dict[str, AggregatedResult] = {}
        sem = asyncio.Semaphore(self.concurrency)

        for condition in conditions:
            logger.info(f"Running condition: {condition}")
            condition_results: list[SampleResult] = []

            async def _eval_one(sample: BenchmarkSample) -> SampleResult:
                async with sem:
                    return await evaluate_sample(
                        sample,
                        condition,  # noqa: B023 - closure is consumed within this iteration
                        self.llm_func,
                        self.llm_kwargs,
                        pipeline_config=self.pipeline_config,
                        trace_dir=self.output_dir,
                    )

            tasks = [asyncio.create_task(_eval_one(s)) for s in samples]

            for done_count, fut in enumerate(asyncio.as_completed(tasks), start=1):
                result = await fut
                condition_results.append(result)

                if progress_callback:
                    await progress_callback(done_count, len(samples), result.sample_id, condition)

                # Live progress
                if done_count % 10 == 0 or done_count == len(samples):
                    avg_em = sum(r.em for r in condition_results) / len(condition_results) * 100
                    avg_f1 = sum(r.f1 for r in condition_results) / len(condition_results) * 100
                    logger.info(
                        f"  [{condition}] {done_count}/{len(samples)} — "
                        f"EM={avg_em:.1f}% F1={avg_f1:.1f}%"
                    )

            agg = aggregate_results(condition_results, dataset_name, condition)
            all_aggregated[condition] = agg

        return all_aggregated


# ─────────────────────────────────────────────────────────────────────
# Convenience: run from sync context
# ─────────────────────────────────────────────────────────────────────


def run_benchmark_sync(
    llm_func,
    dataset_name: str,
    llm_kwargs: dict | None = None,
    **kwargs,
) -> dict[str, AggregatedResult]:
    """Sync wrapper for BenchmarkRunner.run()."""
    runner = BenchmarkRunner(llm_func=llm_func, llm_kwargs=llm_kwargs)
    return asyncio.run(runner.run(dataset_name, **kwargs))

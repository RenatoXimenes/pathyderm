"""
Benchmark report generator.

Produces a rich Markdown table comparing PathRAG results against
published baselines, replicating the format of Tables 1-4 in the
PRISM paper.
"""

from __future__ import annotations

from datetime import datetime

from .baselines import get_baselines
from .schema import AggregatedResult


def _fmt(val: float | None, decimals: int = 2) -> str:
    """Format a metric value, or '-' if None/zero."""
    if val is None:
        return "-"
    return f"{val:.{decimals}f}"


def generate_report(
    results: dict[str, AggregatedResult],
    dataset_name: str,
    model_name: str = "PathRAG",
    extra_info: dict | None = None,
) -> str:
    """Generate a comprehensive Markdown benchmark report.

    Args:
        results: condition → AggregatedResult mapping.
        dataset_name: Name of the dataset evaluated.
        model_name: Display name for PathRAG in the table.
        extra_info: Optional dict with run metadata.

    Returns:
        Complete Markdown report as a string.
    """
    lines: list[str] = []
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # --- Header ---
    lines.append(f"# Academic Benchmark Report — {dataset_name}")
    lines.append("")
    lines.append(f"- **Date**: {now}")
    lines.append(f"- **Dataset**: {dataset_name}")
    if extra_info:
        for k, v in extra_info.items():
            lines.append(f"- **{k}**: {v}")

    first_result = next(iter(results.values()), None)
    if first_result:
        lines.append(f"- **Samples**: {first_result.num_samples}")
        lines.append(f"- **Total Time**: {first_result.total_elapsed_s:.1f}s")
    lines.append("")

    # --- Retrieval Performance (vs baselines) ---
    baselines = get_baselines(dataset_name)

    lines.append("## Retrieval Performance")
    lines.append("")
    lines.append("| Method | Precision | Recall | F1 | #Passages |")
    lines.append("|--------|-----------|--------|-----|-----------|")

    # Published baselines
    for method, scores in baselines.items():
        p = _fmt(scores.get("precision"))
        r = _fmt(scores.get("recall"))
        # Compute F1 from P/R if not given
        pv = scores.get("precision")
        rv = scores.get("recall")
        if pv and rv and pv + rv > 0:
            f1v = 2 * pv * rv / (pv + rv)
            f1 = _fmt(f1v)
        else:
            f1 = "-"
        lines.append(f"| {method} | {p} | {r} | {f1} | - |")

    # Our results — prefer pathrag_pipeline, fallback to retrieved_only
    ours_key = "pathrag_pipeline" if "pathrag_pipeline" in results else "retrieved_only"
    ours_label = "PathRAG Pipeline" if ours_key == "pathrag_pipeline" else "LLM-only"
    if ours_key in results:
        r = results[ours_key]
        lines.append(
            f"| **{model_name} ({ours_label}) (Ours)** | "
            f"**{_fmt(r.passage_precision)}** | "
            f"**{_fmt(r.passage_recall)}** | "
            f"**{_fmt(r.passage_f1)}** | "
            f"**{_fmt(r.avg_num_retrieved, 1)}** |"
        )
    lines.append("")

    # --- QA Performance (vs baselines) ---
    lines.append("## QA Performance (Retrieved Evidence Only)")
    lines.append("")
    lines.append("| Method | EM | F1 |")
    lines.append("|--------|------|------|")

    for method, scores in baselines.items():
        em = _fmt(scores.get("em"))
        f1 = _fmt(scores.get("f1"))
        if em == "-" and f1 == "-":
            continue  # Skip retrieval-only baselines
        lines.append(f"| {method} | {em} | {f1} |")

    if ours_key in results:
        r = results[ours_key]
        lines.append(
            f"| **{model_name} ({ours_label}) (Ours)** | **{_fmt(r.em)}** | **{_fmt(r.f1)}** |"
        )
    lines.append("")

    # --- QA by Condition ---
    lines.append("## QA Performance by Condition")
    lines.append("")
    lines.append("| Condition | EM | F1 | Avg Latency (ms) |")
    lines.append("|-----------|------|------|-------------------|")

    condition_labels = {
        "full_context": "Full Context (all passages)",
        "pathrag_pipeline": "PathRAG Pipeline (Reranker + Multi-hop Rescue)",
        "retrieved_only": "Retrieved Only (LLM selector)",
        "gold_only": "Gold Only (oracle)",
    }
    for cond, label in condition_labels.items():
        if cond in results:
            r = results[cond]
            lines.append(f"| {label} | {_fmt(r.em)} | {_fmt(r.f1)} | {_fmt(r.avg_elapsed_ms, 0)} |")
    lines.append("")

    # --- Fact-level (if available) ---
    has_sp = any(r.sp_f1 > 0 for r in results.values())
    if has_sp:
        lines.append("## Fact-level Retrieval (Sentence-level)")
        lines.append("")
        lines.append("| Condition | SP EM | SP F1 | SP Precision | SP Recall |")
        lines.append("|-----------|-------|-------|--------------|-----------|")
        for cond, label in condition_labels.items():
            if cond in results:
                r = results[cond]
                lines.append(
                    f"| {label} | {_fmt(r.sp_em)} | {_fmt(r.sp_f1)} | "
                    f"{_fmt(r.sp_precision)} | {_fmt(r.sp_recall)} |"
                )
        lines.append("")

    # --- Joint metrics (if available) ---
    has_joint = any(r.joint_f1 > 0 for r in results.values())
    if has_joint:
        lines.append("## Joint Metrics (Answer × Evidence)")  # noqa: RUF001 - report heading
        lines.append("")
        lines.append("| Condition | Joint EM | Joint F1 |")
        lines.append("|-----------|----------|----------|")
        for cond, label in condition_labels.items():
            if cond in results:
                r = results[cond]
                lines.append(f"| {label} | {_fmt(r.joint_em)} | {_fmt(r.joint_f1)} |")
        lines.append("")

    # --- Summary ---
    lines.append("---")
    lines.append(f"*Generated by PathRAG Academic Benchmark Harness — {now}*")
    lines.append("")

    return "\n".join(lines)

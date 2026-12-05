#!/usr/bin/env python3
"""
Postrun analysis of TestRuns — minimum metrics + paired comparison.

Calcula:
  - accuracy_total (already in the report)
  - accuracy_by_question_type (single_hop, multi_hop, identifier_lookup)
  - p50/p95/p99 latency_ms
  - token_usage stats
  - if A/B/C/D/E is available: accuracy by category

Paired comparison (2 runs):
  - McNemar test
  - Bootstrap 95% CI of the accuracy delta
  - Wins / Losses / Ties

Uso:
  # 1 run metrics
  python scripts/benchmark/analyze_run.py --run relatorio_xxx.json

  # Paired Comparison
  python scripts/benchmark/analyze_run.py \\
      --run-a baseline.json --run-b variant.json
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys

# Question classification heuristic — no domain hardcode
_NAMED_ENTITY_RE = re.compile(
    r"\b[A-ZÀ-Þ][a-zà-ÿ]+(?:\s+(?:de|da|do|dos|das|e)?\s*[A-ZÀ-Þ][a-zà-ÿ]+)+\b"
)
_COMPARATIVE = re.compile(
    r"\b(antes|depois|após|entre|comparada?|comparado|diferença|relação|"
    r"mesmo|mesma|ambos|ambas|consolid|relacione|qual\s+a\s+diferença|"
    r"quanto\s+tempo)\b",
    re.IGNORECASE,
)
_IDENTIFIER_PATTERN = re.compile(
    r"\b(?:id\s+)?[a-f0-9]{6,}\b|"
    r"\b[a-zA-Z]{2,}\d{3,}\b|"
    r"id_doc:|protocolo|cnpj|cpf|oab",
    re.IGNORECASE,
)


def classify_question(q: str) -> str:
    """Classify single-hop, multi-hop, and identifier lookup dynamically."""
    if not q:
        return "unknown"

    has_id = bool(_IDENTIFIER_PATTERN.search(q))
    entities = _NAMED_ENTITY_RE.findall(q)
    distinct_entities = len({e.strip().lower() for e in entities})
    is_comparative = bool(_COMPARATIVE.search(q))

    if has_id and distinct_entities <= 1 and not is_comparative:
        return "identifier_lookup"
    if distinct_entities >= 2 or is_comparative or len(q) > 250:
        return "multi_hop"
    return "single_hop"


def percentile(values: list[float], p: float) -> float:
    """Calculate a percentile using the standard library."""
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * p
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return s[int(k)]
    return s[f] + (s[c] - s[f]) * (k - f)


def analyze_single_run(report: dict) -> dict:
    """One-run metrics."""
    details = report.get("details") or []
    n = len(details)
    if n == 0:
        return {"error": "empty details"}

    correct = sum(1 for d in details if d.get("is_correct"))
    accuracy = correct / n

    # Per question type
    by_type: dict[str, list[bool]] = {}
    for d in details:
        qt = classify_question(d.get("q", ""))
        by_type.setdefault(qt, []).append(bool(d.get("is_correct")))

    accuracy_by_type = {
        qt: {
            "n": len(arr),
            "correct": sum(arr),
            "accuracy": sum(arr) / len(arr) if arr else 0,
        }
        for qt, arr in by_type.items()
    }

    # Latency
    latencies = [int(d.get("elapsed_ms") or 0) for d in details if d.get("elapsed_ms")]
    if latencies:
        latency_stats = {
            "p50_ms": int(percentile(latencies, 0.5)),
            "p95_ms": int(percentile(latencies, 0.95)),
            "p99_ms": int(percentile(latencies, 0.99)),
            "max_ms": max(latencies),
            "mean_ms": int(sum(latencies) / len(latencies)),
        }
    else:
        latency_stats = {}

    # Tokens
    tokens = [int(d.get("prompt_tokens") or 0) for d in details]
    if any(t > 0 for t in tokens):
        token_stats = {
            "p50": int(percentile([t for t in tokens if t > 0], 0.5)),
            "p95": int(percentile([t for t in tokens if t > 0], 0.95)),
            "total": sum(tokens),
        }
    else:
        token_stats = {"note": "prompt_tokens not populated"}

    return {
        "n": n,
        "correct": correct,
        "accuracy": accuracy,
        "accuracy_pct": round(accuracy * 100, 2),
        "by_question_type": accuracy_by_type,
        "latency": latency_stats,
        "tokens": token_stats,
    }


def _index_by_idx(report: dict) -> dict:
    return {d.get("idx"): d for d in (report.get("details") or [])}


def mcnemar_p_value(b: int, c: int) -> float:
    """
    McNemar exact test (binomial). b/c are discordant pairs:
    - b: A errou & B acertou (B helps)
    - c: A acertou & B errou (B hurts)
    Two-sided p-value.
    """
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    # Soma binomial cumulativa P(X≤k | n, 0.5) * 2
    # Com n pequeno, soma direta
    log_p_total = -n * math.log(2)
    p_lower = 0.0
    for i in range(k + 1):
        # C(n,i) using lgamma
        log_c = math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
        p_lower += math.exp(log_c + log_p_total)
    return min(1.0, 2 * p_lower)


def bootstrap_delta_ci(
    deltas: list[int], n_boot: int = 5000, ci: float = 0.95
) -> tuple[float, float, float]:
    """
    Bootstrap percentilee IC of the mean delta (B - A).
    deltas[i] ∈ {-1, 0, +1}: -1 = B errou & A acertou; +1 = B acertou & A errou; 0 = empate.
    """
    import random

    if not deltas:
        return 0.0, 0.0, 0.0
    means = []
    n = len(deltas)
    for _ in range(n_boot):
        sample = [deltas[random.randint(0, n - 1)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    alpha = (1 - ci) / 2
    lo = means[int(alpha * n_boot)]
    hi = means[int((1 - alpha) * n_boot)]
    point = sum(deltas) / n
    return point, lo, hi


def compare_runs(run_a: dict, run_b: dict) -> dict:
    """Paired comparison by idx."""
    a_idx = _index_by_idx(run_a)
    b_idx = _index_by_idx(run_b)
    common = sorted(set(a_idx) & set(b_idx))
    if not common:
        return {"error": "no common questions between runs"}

    wins = losses = ties_correct = ties_wrong = 0
    deltas: list[int] = []
    by_type_pairs: dict[str, list[tuple[bool, bool]]] = {}

    for idx in common:
        a = a_idx[idx]
        b = b_idx[idx]
        ac = bool(a.get("is_correct"))
        bc = bool(b.get("is_correct"))
        qt = classify_question(a.get("q") or b.get("q", ""))
        by_type_pairs.setdefault(qt, []).append((ac, bc))

        if ac and not bc:
            losses += 1
            deltas.append(-1)
        elif bc and not ac:
            wins += 1
            deltas.append(1)
        elif ac and bc:
            ties_correct += 1
            deltas.append(0)
        else:
            ties_wrong += 1
            deltas.append(0)

    pval = mcnemar_p_value(wins, losses)
    point, lo, hi = bootstrap_delta_ci(deltas)

    type_summary = {}
    for qt, pairs in by_type_pairs.items():
        a_acc = sum(1 for ac, bc in pairs if ac) / len(pairs)
        b_acc = sum(1 for ac, bc in pairs if bc) / len(pairs)
        type_summary[qt] = {
            "n": len(pairs),
            "a_accuracy": round(a_acc, 3),
            "b_accuracy": round(b_acc, 3),
            "delta_pp": round((b_acc - a_acc) * 100, 2),
        }

    return {
        "n_paired": len(common),
        "a_correct": sum(1 for idx in common if a_idx[idx].get("is_correct")),
        "b_correct": sum(1 for idx in common if b_idx[idx].get("is_correct")),
        "wins_b": wins,
        "losses_b": losses,
        "ties_correct": ties_correct,
        "ties_wrong": ties_wrong,
        "delta_pp_point": round(point * 100, 2),
        "delta_pp_ci95": [round(lo * 100, 2), round(hi * 100, 2)],
        "mcnemar_p": round(pval, 4),
        "significant_at_005": pval < 0.05,
        "by_question_type": type_summary,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", help="Path do report único")
    parser.add_argument("--run-a", help="Run A (baseline) para comparação")
    parser.add_argument("--run-b", help="Run B (variant) para comparação")
    parser.add_argument("--abcde", help="Path opcional do JSON A/B/C/D/E")
    args = parser.parse_args()

    if args.run and not (args.run_a or args.run_b):
        with open(args.run) as f:
            report = json.load(f)
        analysis = analyze_single_run(report)
        if args.abcde:
            with open(args.abcde) as f:
                cat = json.load(f)
            analysis["abcde"] = cat.get("summary")

        print(json.dumps(analysis, indent=2, ensure_ascii=False))
        return

    if args.run_a and args.run_b:
        with open(args.run_a) as f:
            ra = json.load(f)
        with open(args.run_b) as f:
            rb = json.load(f)
        single_a = analyze_single_run(ra)
        single_b = analyze_single_run(rb)
        comparison = compare_runs(ra, rb)
        out = {
            "run_a": single_a,
            "run_b": single_b,
            "paired_comparison": comparison,
        }
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return

    parser.print_help()
    sys.exit(2)


if __name__ == "__main__":
    main()

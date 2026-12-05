---
name: Benchmark reproduction issue
about: You ran the benchmark and got results that don't match the README
title: '[BENCHMARK] '
labels: benchmark, reproducibility
assignees: ''
---

## Reported number

Which benchmark result didn't match? Paste the README claim and the line you got from your run.

| | Expected (README) | Observed (your run) |
|---|---|---|
| Accuracy | | |
| Dataset | | |
| Model | | |
| Hardware | | |

## Reproduction steps

```bash
# exact commands you ran
make benchmark BENCHMARK_ARGS="--dataset hotpotqa --limit 100 --conditions retrieved_only"
```

## Environment

- Pathyderm commit SHA:
- LLM provider/model + version:
- Hardware (CPU/GPU + VRAM):
- Postgres version:
- Dataset hash (if applicable):

## What you saw

Attach `benchmark/reports/academic/<your-run>.json` if possible, or paste relevant lines.

## Hypothesis

What you think might explain the difference (model version, GPU vs CPU, etc.). Optional.

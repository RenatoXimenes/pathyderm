# Benchmarks

`make benchmark` runs the public HotpotQA distractor evaluation with 20
validation examples and the `retrieved_only` condition. The runner downloads
the dataset with Hugging Face Datasets. Reports go to `benchmark/reports/academic/`
by default. [HotpotQA dataset card](https://huggingface.co/datasets/hotpotqa/hotpot_qa)

Set `BENCHMARK_API_KEY`, `BENCHMARK_LLM_PROVIDER`, and `BENCHMARK_LLM_MODEL`
in your shell. Set `BENCHMARK_BASE_URL` when using an OpenAI-compatible service
with a custom endpoint.

```bash
make benchmark
make benchmark BENCHMARK_ARGS="--dataset hotpotqa --limit 100 --conditions retrieved_only"
make benchmark BENCHMARK_ARGS=--help
uv run --locked --extra benchmark python scripts/benchmark/run_ultradomain_benchmark.py --help
```

The local-corpus QA harness is `scripts/benchmark/run_local_qa.py`. Run it with
`--help` for options. It uses an existing database and its configured providers,
and expects a user-supplied question set. Those datasets are kept out of Git.

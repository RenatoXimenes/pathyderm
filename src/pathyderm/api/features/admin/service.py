import asyncio
import csv
import io
import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path

from fastapi import HTTPException

from .utils import (
    BEIR_DENSE_CSV_URL,
    PROJECT_ROOT,
    REPORTS_DIR,
    _iter_jsonl,
    _parse_float_or_none,
)

# Define constants here or import?
# REPORTS_DIR etc are used.
EVAL_SCRIPT = PROJECT_ROOT / "scripts" / "eval" / "eval_pathrag_scifact_beir.py"
SUITE_SCRIPT = PROJECT_ROOT / "scripts" / "eval" / "run_benchmark_suite.py"
RAGAS_SCRIPT = PROJECT_ROOT / "scripts" / "eval" / "eval_ragas.py"
RAGAS_PYTHON = PROJECT_ROOT / ".venv-ragas" / "bin" / "python"


def _report_summary_from_file(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    metrics = data.get("metrics", {})
    ndcg = metrics.get("ndcg", {})
    recall = metrics.get("recall", {})
    map_scores = metrics.get("map", {})
    mrr = metrics.get("mrr", {})
    cfg = data.get("config", {})

    return {
        "name": path.name,
        "timestamp_utc": data.get("timestamp_utc"),
        "namespace": cfg.get("namespace"),
        "dataset_name": Path(str(cfg.get("dataset_dir") or "")).name or None,
        "split": cfg.get("split"),
        "embedding_model": cfg.get("embedding_model"),
        "top_k": cfg.get("top_k"),
        "max_corpus": cfg.get("max_corpus"),
        "max_queries": cfg.get("max_queries"),
        "qrels_queries": data.get("counts", {}).get("qrels_queries"),
        "ndcg_at_10": ndcg.get("NDCG@10"),
        "recall_at_10": recall.get("Recall@10"),
        "map_at_10": map_scores.get("MAP@10"),
        "mrr_at_10": mrr.get("MRR@10"),
    }


def _ragas_summary_from_file(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    cfg = data.get("config", {})
    ragas = (data.get("metrics") or {}).get("ragas") or {}
    return {
        "name": path.name,
        "timestamp_utc": data.get("timestamp_utc"),
        "dataset_name": Path(str(cfg.get("dataset_dir") or "")).name or None,
        "split": cfg.get("split"),
        "status": data.get("status"),
        "llm_model": cfg.get("llm_model"),
        "embedding_model": cfg.get("embedding_model"),
        "queries_evaluated": (data.get("counts") or {}).get("queries_evaluated"),
        "faithfulness": ragas.get("faithfulness"),
        "answer_relevancy": ragas.get("answer_relevancy"),
        "context_precision": ragas.get("context_precision"),
        "context_recall": ragas.get("context_recall"),
    }


def _fetch_public_reference_metrics() -> list[dict]:
    refs = {
        "bm25_scifact": {
            "id": "bm25_scifact",
            "name": "BM25 (BEIR SciFact)",
            "ndcg10": None,
            "recall10": None,
            "map10": None,
            "mrr10": None,
            "source": "BEIR dense/lexical sheet (NDCG only). MAP/MRR/Recall SciFact nao publicados nessa fonte.",
            "url": "https://docs.google.com/spreadsheets/d/1L8aACyPaXrL8iEelJLGqlMqXKPX2oSP_R10pZoy77Ns/edit#gid=0",
        },
        "contriever_scifact": {
            "id": "contriever_scifact",
            "name": "Contriever (BEIR SciFact)",
            "ndcg10": None,
            "recall10": None,
            "map10": None,
            "mrr10": None,
            "source": "BEIR dense/lexical sheet (NDCG only). MAP/MRR/Recall SciFact nao publicados nessa fonte.",
            "url": "https://docs.google.com/spreadsheets/d/1L8aACyPaXrL8iEelJLGqlMqXKPX2oSP_R10pZoy77Ns/edit#gid=0",
        },
        "ance_scifact": {
            "id": "ance_scifact",
            "name": "ANCE / dense retriever (BEIR)",
            "ndcg10": None,
            "recall10": None,
            "map10": None,
            "mrr10": None,
            "source": "BEIR dense/lexical sheet (NDCG only). MAP/MRR/Recall SciFact nao publicados nessa fonte.",
            "url": "https://docs.google.com/spreadsheets/d/1L8aACyPaXrL8iEelJLGqlMqXKPX2oSP_R10pZoy77Ns/edit#gid=0",
        },
        "e5_scifact": {
            "id": "e5_scifact",
            "name": "E5-large-v2 (community reports)",
            "ndcg10": None,
            "recall10": None,
            "map10": None,
            "mrr10": None,
            "source": "MTEB leaderboard nao publica MAP/MRR de SciFact no mesmo formato BEIR.",
            "url": "https://huggingface.co/spaces/mteb/leaderboard",
        },
        "bge_scifact": {
            "id": "bge_scifact",
            "name": "bge-large-en-v1.5 (community reports)",
            "ndcg10": None,
            "recall10": None,
            "map10": None,
            "mrr10": None,
            "source": "MTEB leaderboard nao publica MAP/MRR de SciFact no mesmo formato BEIR.",
            "url": "https://huggingface.co/spaces/mteb/leaderboard",
        },
        "cohere_scifact": {
            "id": "cohere_scifact",
            "name": "Cohere Embed (API examples)",
            "ndcg10": None,
            "recall10": None,
            "map10": None,
            "mrr10": None,
            "source": "BEIR API examples sao scripts; nao ha tabela publica padronizada de MAP/MRR SciFact.",
            "url": "https://github.com/beir-cellar/beir/tree/main/examples/retrieval/evaluation/apis",
        },
    }

    model_map = {
        "BM25-Anserini": "bm25_scifact",
        "Contriever": "contriever_scifact",
        "ANCE": "ance_scifact",
    }

    try:
        with urllib.request.urlopen(BEIR_DENSE_CSV_URL, timeout=20) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        reader = csv.DictReader(io.StringIO(raw))
        for row in reader:
            model = str(row.get("Model ") or row.get("Model") or "").strip()
            if not model:
                continue
            ref_id = None
            for key, mapped in model_map.items():
                if model.startswith(key):
                    ref_id = mapped
                    break
            if not ref_id:
                continue
            ndcg = _parse_float_or_none(row.get("SciFact"))
            if ndcg is not None:
                refs[ref_id]["ndcg10"] = ndcg
    except Exception:
        # Keep static defaults if remote source is unavailable.
        pass

    return list(refs.values())


def _load_beir_dataset(dataset_dir: Path, split: str):
    corpus_path = dataset_dir / "corpus.jsonl"
    queries_path = dataset_dir / "queries.jsonl"
    qrels_path = dataset_dir / "qrels" / f"{split}.tsv"

    if not corpus_path.exists() or not queries_path.exists() or not qrels_path.exists():
        return {}, {}, {}

    corpus = {}
    for row in _iter_jsonl(corpus_path):
        rid = str(row.get("_id", "")).strip()
        if rid:
            corpus[rid] = row

    queries = {}
    for row in _iter_jsonl(queries_path):
        qid = str(row.get("_id", "")).strip()
        if qid:
            queries[qid] = row.get("text", "") or ""

    qrels = {}
    with qrels_path.open("r", encoding="utf-8") as f:
        header_seen = False
        for line in f:
            line = line.strip()
            if not line:
                continue
            if not header_seen:
                header_seen = True
                if line.lower().startswith("query-id"):
                    continue
            parts = line.split("\t")
            if len(parts) < 3:
                continue
            qid, did, score = parts[0], parts[1], parts[2]
            try:
                s = int(score)
            except Exception:
                continue
            if s <= 0:
                continue
            qrels.setdefault(qid, {})[did] = s

    return corpus, queries, qrels


def _filter_eval_scope(corpus, queries, qrels, max_corpus=None, max_queries=None):
    corpus_ids = sorted(corpus.keys())
    if max_corpus is not None:
        rel_doc_ids = sorted(
            {did for rels in qrels.values() for did in rels.keys() if did in corpus}
        )
        selected = []
        seen = set()
        for did in rel_doc_ids:
            if did not in seen:
                selected.append(did)
                seen.add(did)
            if len(selected) >= max_corpus:
                break
        if len(selected) < max_corpus:
            for did in corpus_ids:
                if did in seen:
                    continue
                selected.append(did)
                seen.add(did)
                if len(selected) >= max_corpus:
                    break
        corpus_ids = selected

    corpus_set = set(corpus_ids)
    corpus_f = {cid: corpus[cid] for cid in corpus_ids}

    qrels_f = {}
    for qid in sorted(qrels.keys()):
        rels = {did: int(s) for did, s in qrels[qid].items() if did in corpus_set and int(s) > 0}
        if rels:
            qrels_f[qid] = rels

    query_ids = [qid for qid in sorted(queries.keys()) if qid in qrels_f]
    if max_queries is not None:
        query_ids = query_ids[:max_queries]

    qset = set(query_ids)
    queries_f = {qid: queries[qid] for qid in query_ids}
    qrels_f = {qid: qrels_f[qid] for qid in qrels_f if qid in qset}
    return corpus_f, queries_f, qrels_f


def _estimate_tokens_heuristic(corpus: dict, queries: dict):
    corpus_chars = 0
    for did in sorted(corpus.keys()):
        d = corpus[did]
        title = (d.get("title") or "").strip()
        text = (d.get("text") or "").strip()
        corpus_chars += len((title + "\n\n" + text).strip())

    query_chars = sum(len(queries[qid] or "") for qid in sorted(queries.keys()))
    corpus_tokens = int(round(corpus_chars / 4.0))
    query_tokens = int(round(query_chars / 4.0))
    return corpus_tokens, query_tokens


async def execute_benchmark_script(
    dataset_name: str,
    dataset_dir: Path,
    beir_dir: Path,
    split: str,
    namespace: str,
    top_k: int,
    k_values: str,
    output_json: Path,
    api_key: str,
    default_base_url: str,
    reset_namespace: bool = True,
    max_corpus: int = None,
    max_queries: int = None,
    embedding_model: str = None,
    extraction_model: str = None,
    openai_base_url: str = None,
    baseline_report_name: str = None,
):
    if not EVAL_SCRIPT.exists():
        raise HTTPException(status_code=404, detail=f"Eval script not found: {EVAL_SCRIPT}")

    cmd = [
        "python3",
        str(EVAL_SCRIPT),
        "--dataset-dir",
        str(dataset_dir),
        "--beir-dir",
        str(beir_dir),
        "--split",
        split,
        "--namespace",
        namespace,
        "--top-k",
        str(top_k),
        "--k-values",
        k_values,
        "--output-json",
        str(output_json),
    ]

    if reset_namespace:
        cmd.append("--reset-namespace")
    if max_corpus is not None:
        cmd.extend(["--max-corpus", str(max_corpus)])
    if max_queries is not None:
        cmd.extend(["--max-queries", str(max_queries)])
    if embedding_model:
        cmd.extend(["--embedding-model", embedding_model])
    if extraction_model:
        cmd.extend(["--extraction-model", extraction_model])

    effective_base_url = openai_base_url or default_base_url
    if effective_base_url:
        cmd.extend(["--openai-base-url", effective_base_url])

    if baseline_report_name:
        baseline_candidate = REPORTS_DIR / baseline_report_name
        if baseline_candidate.exists() and baseline_candidate.is_file():
            cmd.extend(["--baseline-json", str(baseline_candidate)])

    env = os.environ.copy()
    env["OPENAI_API_KEY"] = api_key

    started = time.time()

    def _run_subprocess():
        return subprocess.run(
            cmd,
            cwd=str(PROJECT_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    result = await asyncio.to_thread(_run_subprocess)
    elapsed = round(time.time() - started, 2)

    return result, elapsed

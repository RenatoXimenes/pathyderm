"""
MultiHopRAG adapter.

Unlike the other datasets, MultiHopRAG has a **separate corpus** of ~600
news articles. Each query references evidence articles from that corpus.

The adapter loads both corpus and queries, then assembles the retrieval
pool for each question (gold articles + random distractors from corpus).

HuggingFace dataset: yixuantt/MultiHopRAG
"""

from __future__ import annotations

import random

from ..schema import BenchmarkSample, Passage


def load_multihoprag(
    split: str = "train",
    limit: int = 0,
    offset: int = 0,
    pool_size: int = 10,
    seed: int = 42,
) -> list[BenchmarkSample]:
    """Load MultiHopRAG from HuggingFace.

    Args:
        split: HF split name (dataset may only have 'train').
        limit: Max samples. 0 = all.
        offset: Skip first N.
        pool_size: Number of passages per question (gold + distractors).
            Distractors are sampled randomly from the corpus.
        seed: Random seed for distractor sampling reproducibility.
    """
    from datasets import load_dataset

    try:
        ds = load_dataset("yixuantt/MultiHopRAG")
    except Exception:
        ds = load_dataset("yixuantt/MultiHopRAG", trust_remote_code=True)

    # --- Load corpus ---
    # MultiHopRAG typically has a 'corpus' split and a 'MultiHopRAG' split
    corpus_data = None
    queries_data = None

    available_splits = list(ds.keys())
    for sname in available_splits:
        sample_row = ds[sname][0]
        keys = set(sample_row.keys())
        # Corpus rows typically have 'body'/'content' but no 'answer'
        if "body" in keys or ("content" in keys and "answer" not in keys):
            corpus_data = ds[sname]
        elif "query" in keys or "question" in keys:
            queries_data = ds[sname]

    # Fallback: try known split names
    if corpus_data is None and "corpus" in ds:
        corpus_data = ds["corpus"]
    if queries_data is None:
        for candidate in ("MultiHopRAG", "queries", "test", "train"):
            if candidate in ds and candidate != "corpus":
                queries_data = ds[candidate]
                break

    if corpus_data is None or queries_data is None:
        raise ValueError(
            f"Could not identify corpus/queries splits in MultiHopRAG. "
            f"Available splits: {available_splits}"
        )

    # Build corpus index: id → Passage
    corpus_passages: dict[str, Passage] = {}
    corpus_list: list[Passage] = []
    for cidx, crow in enumerate(corpus_data):
        doc_id = str(crow.get("id", crow.get("title", cidx)))
        title = str(crow.get("title", f"article_{cidx}"))
        body = crow.get("body", crow.get("content", crow.get("text", "")))
        p = Passage(
            id=doc_id,
            title=title,
            text=body,
        )
        corpus_passages[doc_id] = p
        # Also index by title for fuzzy matching
        corpus_passages[title] = p
        corpus_list.append(p)

    rng = random.Random(seed)

    # --- Build samples ---
    samples: list[BenchmarkSample] = []
    end = len(queries_data) if limit <= 0 else min(offset + limit, len(queries_data))

    for qidx in range(offset, end):
        qrow = queries_data[qidx]
        sample_id = str(qrow.get("id", qrow.get("_id", qidx)))
        question = qrow.get("query", qrow.get("question", ""))
        answer = qrow.get("answer", "")
        qtype = qrow.get("type", qrow.get("question_type", ""))

        # --- Identify gold evidence ---
        evidence_list = qrow.get("evidence_list", [])
        # evidence_list can be list of dicts or list of IDs
        gold_ids: set[str] = set()
        gold_passages: list[Passage] = []

        if isinstance(evidence_list, list):
            for ev in evidence_list:
                if isinstance(ev, dict):
                    # Could have 'id', 'title', or 'fact_id'
                    eid = str(ev.get("id", ev.get("title", ev.get("fact_id", ""))))
                else:
                    eid = str(ev)
                if eid and eid in corpus_passages:
                    gold_ids.add(eid)
                    gold_passages.append(corpus_passages[eid])

        # --- Sample distractors ---
        num_distractors = max(0, pool_size - len(gold_passages))
        available = [p for p in corpus_list if p.id not in gold_ids]
        distractors = rng.sample(available, min(num_distractors, len(available)))

        pool = gold_passages + distractors
        rng.shuffle(pool)

        samples.append(
            BenchmarkSample(
                id=sample_id,
                question=question,
                answer=answer,
                passages=pool,
                gold_passage_ids=gold_ids,
                gold_facts=[],
                metadata={"type": qtype, "dataset": "multihoprag"},
            )
        )

    return samples

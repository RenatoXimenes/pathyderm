"""
2WikiMultihopQA adapter.

Format is nearly identical to HotpotQA distractor: each sample has
context paragraphs and supporting_facts as (title, sent_id) pairs.

HuggingFace dataset: dgslibisey/2WikiMultihopQA (or direct download).
"""

from __future__ import annotations

from ..schema import BenchmarkSample, Passage


def load_twowiki(
    split: str = "validation",
    limit: int = 0,
    offset: int = 0,
) -> list[BenchmarkSample]:
    """Load 2WikiMultihopQA from HuggingFace.

    Args:
        split: 'validation' or 'train'.
        limit: Max samples. 0 = all.
        offset: Skip first N.
    """
    from datasets import load_dataset

    try:
        ds = load_dataset("dgslibisey/2WikiMultihopQA", split=split)
    except Exception:
        ds = load_dataset("dgslibisey/2WikiMultihopQA", split=split, trust_remote_code=True)

    samples: list[BenchmarkSample] = []
    end = len(ds) if limit <= 0 else min(offset + limit, len(ds))

    for idx in range(offset, end):
        row = ds[idx]
        sample_id = str(row.get("_id", row.get("id", idx)))
        question = row["question"]
        answer = row["answer"]

        # --- Build passages ---
        # 2Wiki has same context format as HotpotQA
        context_raw = row.get("context", {})
        if isinstance(context_raw, dict):
            context_titles = context_raw.get("title", [])
            context_sentences = context_raw.get("sentences", [])
        elif isinstance(context_raw, list):
            # Some HF versions store as list of [title, [sents]]
            context_titles = [c[0] for c in context_raw]
            context_sentences = [c[1] for c in context_raw]
        else:
            context_titles, context_sentences = [], []

        passages: list[Passage] = []
        for title, sents in zip(context_titles, context_sentences, strict=False):
            if isinstance(sents, list):
                passages.append(
                    Passage(
                        id=title,
                        title=title,
                        text=" ".join(sents),
                        sentences=list(sents),
                    )
                )

        # --- Gold evidence ---
        sp_raw = row.get("supporting_facts", {})
        if isinstance(sp_raw, dict):
            sp_titles = sp_raw.get("title", [])
            sp_sent_ids = sp_raw.get("sent_id", [])
        elif isinstance(sp_raw, list):
            sp_titles = [s[0] for s in sp_raw]
            sp_sent_ids = [s[1] for s in sp_raw]
        else:
            sp_titles, sp_sent_ids = [], []

        gold_facts = list(zip(sp_titles, sp_sent_ids, strict=False))
        gold_passage_ids = set(sp_titles)

        qtype = row.get("type", "")

        samples.append(
            BenchmarkSample(
                id=sample_id,
                question=question,
                answer=answer,
                passages=passages,
                gold_passage_ids=gold_passage_ids,
                gold_facts=gold_facts,
                metadata={"type": qtype, "dataset": "twowiki"},
            )
        )

    return samples

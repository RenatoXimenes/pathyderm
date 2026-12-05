"""
HotpotQA adapter — distractor setting.

Each sample has 10 context paragraphs (2 gold + 8 distractors) and
a list of supporting_facts as (title, sentence_idx) pairs.

HuggingFace dataset: hotpot_qa / distractor / validation
"""

from __future__ import annotations

from ..schema import BenchmarkSample, Passage


def load_hotpotqa(
    split: str = "validation",
    limit: int = 0,
    offset: int = 0,
) -> list[BenchmarkSample]:
    """Load HotpotQA distractor samples from HuggingFace.

    Args:
        split: 'validation' (7405 samples) or 'train' (90447 samples).
        limit: Max samples to return. 0 = all.
        offset: Skip first N samples.

    Returns:
        List of BenchmarkSample in the common schema.
    """
    from datasets import load_dataset

    ds = load_dataset("hotpotqa/hotpot_qa", "distractor", split=split)

    samples: list[BenchmarkSample] = []
    end = len(ds) if limit <= 0 else min(offset + limit, len(ds))

    for idx in range(offset, end):
        row = ds[idx]
        sample_id = row["id"]
        question = row["question"]
        answer = row["answer"]
        level = row.get("level", "")
        qtype = row.get("type", "")

        # --- Build passages ---
        # context = list of (title, list_of_sentences)
        context_titles: list[str] = row["context"]["title"]
        context_sentences: list[list[str]] = row["context"]["sentences"]

        passages: list[Passage] = []
        for title, sents in zip(context_titles, context_sentences, strict=False):
            passages.append(
                Passage(
                    id=title,
                    title=title,
                    text=" ".join(sents),
                    sentences=list(sents),
                )
            )

        # --- Gold evidence ---
        sp_titles: list[str] = row["supporting_facts"]["title"]
        sp_sent_ids: list[int] = row["supporting_facts"]["sent_id"]
        gold_facts = list(zip(sp_titles, sp_sent_ids, strict=False))
        gold_passage_ids = set(sp_titles)

        samples.append(
            BenchmarkSample(
                id=sample_id,
                question=question,
                answer=answer,
                passages=passages,
                gold_passage_ids=gold_passage_ids,
                gold_facts=gold_facts,
                metadata={"level": level, "type": qtype, "dataset": "hotpotqa"},
            )
        )

    return samples

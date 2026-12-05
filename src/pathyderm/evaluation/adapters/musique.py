"""
MuSiQue adapter.

Each sample has ~20 paragraphs with an `is_supporting` boolean flag.
Gold passages are those where is_supporting=True.

HuggingFace dataset: bdsaglam/musique
"""

from __future__ import annotations

from ..schema import BenchmarkSample, Passage


def load_musique(
    split: str = "validation",
    limit: int = 0,
    offset: int = 0,
    answerable_only: bool = True,
) -> list[BenchmarkSample]:
    """Load MuSiQue from HuggingFace.

    Args:
        split: 'validation' or 'train'.
        limit: Max samples. 0 = all.
        offset: Skip first N.
        answerable_only: If True, skip unanswerable questions (default).
    """
    from datasets import load_dataset

    try:
        ds = load_dataset("bdsaglam/musique", split=split)
    except Exception:
        ds = load_dataset("bdsaglam/musique", split=split, trust_remote_code=True)

    samples: list[BenchmarkSample] = []
    skipped = 0
    count = 0

    for idx in range(len(ds)):
        row = ds[idx]

        # Filter unanswerable if requested
        answerable = row.get("answerable", True)
        if answerable_only and not answerable:
            continue

        # Apply offset
        if skipped < offset:
            skipped += 1
            continue

        sample_id = str(row.get("id", idx))
        question = row["question"]
        answer = row.get("answer", "")

        # --- Build passages ---
        # MuSiQue stores paragraphs as a list of dicts with is_supporting flag
        paragraphs_raw = row.get("paragraphs", [])
        passages: list[Passage] = []
        gold_passage_ids: set[str] = set()

        for para in paragraphs_raw:
            p_idx = str(para.get("idx", len(passages)))
            title = para.get("title", f"paragraph_{p_idx}")
            text = para.get("paragraph_text", "")
            is_supporting = para.get("is_supporting", False)

            pid = f"{title}::{p_idx}"
            passages.append(
                Passage(
                    id=pid,
                    title=title,
                    text=text,
                    sentences=text.split(". ") if text else [],
                )
            )
            if is_supporting:
                gold_passage_ids.add(pid)

        # MuSiQue doesn't have sentence-level supporting facts like HotpotQA
        # Gold evidence is at the paragraph level only.
        samples.append(
            BenchmarkSample(
                id=sample_id,
                question=question,
                answer=answer,
                passages=passages,
                gold_passage_ids=gold_passage_ids,
                gold_facts=[],  # No sentence-level gold for MuSiQue
                metadata={
                    "answerable": answerable,
                    "dataset": "musique",
                },
            )
        )

        count += 1
        if 0 < limit <= count:
            break

    return samples

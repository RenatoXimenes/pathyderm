"""
Evaluation metrics — exact port of HotpotQA official + extensions.

All functions are deterministic (no LLM calls). This guarantees
reproducible scores that can be compared 1:1 with published results.

Reference implementations:
  - HotpotQA: https://github.com/hotpotqa/hotpot/blob/master/hotpot_evaluate_v1.py
  - SQuAD 2.0: https://rajpurkar.github.io/SQuAD-explorer/
"""

from __future__ import annotations

from collections import Counter

from .normalize import normalize_answer

# ─────────────────────────────────────────────────────────────────────
# 1. Answer-level metrics
# ─────────────────────────────────────────────────────────────────────


def exact_match(prediction: str, ground_truth: str) -> bool:
    """Normalized exact match (case/article/punct insensitive)."""
    return normalize_answer(prediction) == normalize_answer(ground_truth)


def token_f1(prediction: str, ground_truth: str) -> tuple[float, float, float]:
    """Bag-of-words token-level F1, Precision, Recall.

    Returns (f1, precision, recall). Handles yes/no/noanswer edge cases
    identically to the official HotpotQA evaluator.
    """
    ZERO = (0.0, 0.0, 0.0)

    norm_pred = normalize_answer(prediction)
    norm_gold = normalize_answer(ground_truth)

    # Special handling for boolean / unanswerable answers
    if norm_pred in ("yes", "no", "noanswer") and norm_pred != norm_gold:
        return ZERO
    if norm_gold in ("yes", "no", "noanswer") and norm_pred != norm_gold:
        return ZERO

    pred_tokens = norm_pred.split()
    gold_tokens = norm_gold.split()
    common = Counter(pred_tokens) & Counter(gold_tokens)
    num_same = sum(common.values())

    if num_same == 0:
        return ZERO

    precision = num_same / len(pred_tokens) if pred_tokens else 0.0
    recall = num_same / len(gold_tokens) if gold_tokens else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return f1, precision, recall


# ─────────────────────────────────────────────────────────────────────
# 2. Passage-level retrieval metrics
# ─────────────────────────────────────────────────────────────────────


def passage_precision_recall_f1(
    retrieved_ids: set[str],
    gold_ids: set[str],
) -> tuple[float, float, float]:
    """Passage-level Precision, Recall, F1.

    A passage is "correct" if its ID is in the gold set (matching the
    PRISM paper: "a passage is correct if it contains at least one gold
    supporting sentence").
    """
    if not retrieved_ids:
        return (0.0, 0.0, 0.0)
    if not gold_ids:
        return (0.0, 0.0, 0.0)

    tp = len(retrieved_ids & gold_ids)
    precision = tp / len(retrieved_ids) if retrieved_ids else 0.0
    recall = tp / len(gold_ids) if gold_ids else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
    return precision, recall, f1


# ─────────────────────────────────────────────────────────────────────
# 3. Fact-level (sentence-level) retrieval metrics
# ─────────────────────────────────────────────────────────────────────


def supporting_fact_metrics(
    predicted_sp: list[tuple[str, int]],
    gold_sp: list[tuple[str, int]],
) -> tuple[float, float, float, float]:
    """Sentence-level supporting fact EM, F1, Precision, Recall.

    Each fact = (paragraph_title, sentence_index).
    Exact port of `update_sp` from hotpot_evaluate_v1.py.
    """
    cur_sp_pred = set(map(tuple, predicted_sp))
    gold_sp_set = set(map(tuple, gold_sp))

    tp = fp = fn = 0
    for e in cur_sp_pred:
        if e in gold_sp_set:
            tp += 1
        else:
            fp += 1
    for e in gold_sp_set:
        if e not in cur_sp_pred:
            fn += 1

    prec = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * prec * recall) / (prec + recall) if (prec + recall) > 0 else 0.0
    em = 1.0 if fp + fn == 0 else 0.0

    return em, f1, prec, recall


# ─────────────────────────────────────────────────────────────────────
# 4. Joint metrics
# ─────────────────────────────────────────────────────────────────────


def joint_metrics(
    ans_em: float,
    ans_prec: float,
    ans_recall: float,
    sp_em: float,
    sp_prec: float,
    sp_recall: float,
) -> tuple[float, float, float, float]:
    """Joint EM, F1, Precision, Recall.

    Product of answer and supporting-fact scores (HotpotQA official).
    """
    joint_prec = ans_prec * sp_prec
    joint_recall = ans_recall * sp_recall
    if joint_prec + joint_recall > 0:
        joint_f1 = 2 * joint_prec * joint_recall / (joint_prec + joint_recall)
    else:
        joint_f1 = 0.0
    joint_em = ans_em * sp_em
    return joint_em, joint_f1, joint_prec, joint_recall


# ─────────────────────────────────────────────────────────────────────
# 5. Score a single sample (convenience)
# ─────────────────────────────────────────────────────────────────────


def score_sample(
    prediction: str,
    ground_truth: str,
    retrieved_ids: set[str] | None = None,
    gold_passage_ids: set[str] | None = None,
    predicted_sp: list[tuple[str, int]] | None = None,
    gold_sp: list[tuple[str, int]] | None = None,
) -> dict[str, float]:
    """Compute all applicable metrics for one sample.

    Returns a flat dict with keys like 'em', 'f1', 'passage_precision', etc.
    Missing inputs (e.g. no sp data) are skipped gracefully.
    """
    em = float(exact_match(prediction, ground_truth))
    f1_val, prec, recall = token_f1(prediction, ground_truth)

    result: dict[str, float] = {
        "em": em,
        "f1": f1_val,
        "ans_precision": prec,
        "ans_recall": recall,
    }

    # Passage-level
    if retrieved_ids is not None and gold_passage_ids is not None:
        p_prec, p_recall, p_f1 = passage_precision_recall_f1(retrieved_ids, gold_passage_ids)
        result.update(
            {
                "passage_precision": p_prec,
                "passage_recall": p_recall,
                "passage_f1": p_f1,
                "num_retrieved": len(retrieved_ids),
            }
        )

    # Fact-level
    if predicted_sp is not None and gold_sp is not None:
        sp_em_val, sp_f1_val, sp_prec_val, sp_recall_val = supporting_fact_metrics(
            predicted_sp, gold_sp
        )
        result.update(
            {
                "sp_em": sp_em_val,
                "sp_f1": sp_f1_val,
                "sp_precision": sp_prec_val,
                "sp_recall": sp_recall_val,
            }
        )

        # Joint
        j_em, j_f1, j_prec, j_recall = joint_metrics(
            em,
            prec,
            recall,
            sp_em_val,
            sp_prec_val,
            sp_recall_val,
        )
        result.update(
            {
                "joint_em": j_em,
                "joint_f1": j_f1,
                "joint_precision": j_prec,
                "joint_recall": j_recall,
            }
        )

    return result

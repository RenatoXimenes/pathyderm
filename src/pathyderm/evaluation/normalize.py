"""
Answer normalization — exact port of the SQuAD / HotpotQA standard.

Reference: https://github.com/hotpotqa/hotpot/blob/master/hotpot_evaluate_v1.py

This function is used by every major multi-hop QA benchmark (HotpotQA,
2WikiMultihopQA, MuSiQue, SQuAD 2.0) and must be identical for score
reproducibility.
"""

import re
import string


def normalize_answer(s: str) -> str:
    """Lower-case, remove articles/punctuation/extra whitespace."""

    def remove_articles(text: str) -> str:
        return re.sub(r"\b(a|an|the)\b", " ", text)

    def white_space_fix(text: str) -> str:
        return " ".join(text.split())

    def remove_punc(text: str) -> str:
        exclude = set(string.punctuation)
        return "".join(ch for ch in text if ch not in exclude)

    def lower(text: str) -> str:
        return text.lower()

    return white_space_fix(remove_articles(remove_punc(lower(s))))

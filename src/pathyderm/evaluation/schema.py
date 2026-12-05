"""
Common data schemas for the academic benchmark harness.

Every dataset adapter converts its native format into these structures
so the runner, metrics, and report modules stay dataset-agnostic.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Passage:
    """A single paragraph / article from the retrieval pool."""

    id: str  # unique within a sample (e.g. "title" or "paragraph_idx")
    title: str
    text: str  # full paragraph text
    sentences: list[str] = field(default_factory=list)


@dataclass
class BenchmarkSample:
    """One question-answer instance from a public benchmark."""

    id: str
    question: str
    answer: str  # ground-truth answer string
    passages: list[Passage]  # full retrieval pool (gold + distractors)
    gold_passage_ids: set[str] = field(default_factory=set)
    gold_facts: list[tuple[str, int]] = field(
        default_factory=list
    )  # (title, sentence_idx) for HotpotQA / 2Wiki
    metadata: dict = field(default_factory=dict)  # type, level, hops, etc.


@dataclass
class SampleResult:
    """Result of evaluating one sample under one condition."""

    sample_id: str
    condition: str  # "full_context" | "retrieved_only" | "gold_only"
    generated_answer: str
    retrieved_passage_ids: list[str] = field(default_factory=list)
    predicted_sp: list[tuple[str, int]] = field(default_factory=list)  # predicted supporting facts

    # Answer metrics (filled by scorer)
    em: float = 0.0
    f1: float = 0.0
    ans_precision: float = 0.0
    ans_recall: float = 0.0

    # Retrieval metrics
    passage_precision: float = 0.0
    passage_recall: float = 0.0
    passage_f1: float = 0.0
    num_retrieved: int = 0

    # Fact-level metrics (HotpotQA / 2Wiki only)
    sp_em: float = 0.0
    sp_f1: float = 0.0
    sp_precision: float = 0.0
    sp_recall: float = 0.0

    # Joint metrics
    joint_em: float = 0.0
    joint_f1: float = 0.0
    joint_precision: float = 0.0
    joint_recall: float = 0.0

    # Timing
    elapsed_ms: int = 0

    # Raw context for debugging
    raw_context: str = ""


@dataclass
class AggregatedResult:
    """Aggregated metrics over N samples for one condition."""

    dataset: str
    condition: str
    num_samples: int = 0

    # Answer
    em: float = 0.0
    f1: float = 0.0
    ans_precision: float = 0.0
    ans_recall: float = 0.0

    # Retrieval
    passage_precision: float = 0.0
    passage_recall: float = 0.0
    passage_f1: float = 0.0
    avg_num_retrieved: float = 0.0

    # Fact-level
    sp_em: float = 0.0
    sp_f1: float = 0.0
    sp_precision: float = 0.0
    sp_recall: float = 0.0

    # Joint
    joint_em: float = 0.0
    joint_f1: float = 0.0

    # Timing
    avg_elapsed_ms: float = 0.0
    total_elapsed_s: float = 0.0

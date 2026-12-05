"""
PathRAG ↔ Benchmark adapter.

This module bridges the academic benchmark format to actual LLM execution.
Supports multiple evaluation conditions:

- full_context / retrieved_only / gold_only: LLM-only (baseline)
- pathrag_pipeline: Uses PathRAG's real reranker + focused_qa engine

The adapter is LLM-agnostic: it accepts any async function with the
signature (prompt, system_prompt=...) → str.
"""

from __future__ import annotations

import json
import logging
import re
import time

from .metrics import score_sample
from .schema import BenchmarkSample, SampleResult

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────────────────────────────
# Prompts
# ─────────────────────────────────────────────────────────────────────

SELECTOR_SYSTEM_PROMPT = """You are an evidence selector for multi-hop question answering.
Given a question and a set of candidate paragraphs, identify which paragraphs
contain information necessary to answer the question.

IMPORTANT RULES:
- Only select paragraphs that contain DIRECTLY relevant facts.
- Discard paragraphs that are distractors or only tangentially related.
- Return your selection as a JSON array of paragraph titles.
- Be precise: select the minimum set needed to fully answer the question.

Return ONLY a JSON object in this exact format:
{"selected_titles": ["Title 1", "Title 2"]}
"""

QA_SYSTEM_PROMPT = """You are a precise question-answering system.
Answer the question using ONLY the provided context paragraphs.
Give a short, direct answer — do not explain your reasoning.
If the answer is a yes/no question, respond with just "yes" or "no".
If you cannot find the answer in the context, respond with "unanswerable".
"""

# ─────────────────────────────────────────────────────────────────────
# Context formatting
# ─────────────────────────────────────────────────────────────────────


def _format_passages_for_prompt(
    sample: BenchmarkSample,
    passage_ids: set[str] | None = None,
) -> str:
    """Format passages as numbered context blocks for the LLM."""
    parts: list[str] = []
    for i, p in enumerate(sample.passages, 1):
        if passage_ids is not None and p.id not in passage_ids:
            continue
        parts.append(f"[Paragraph {i}: {p.title}]\n{p.text}\n")
    return "\n".join(parts)


def _format_passages_for_selector(sample: BenchmarkSample) -> str:
    """Format all passages with titles for the selector prompt."""
    parts: list[str] = []
    for i, p in enumerate(sample.passages, 1):
        parts.append(f"[{i}. {p.title}]\n{p.text}\n")
    return "\n".join(parts)


# ─────────────────────────────────────────────────────────────────────
# Convert benchmark passages → PathRAG chunk format
# ─────────────────────────────────────────────────────────────────────


def _passages_to_chunks(sample: BenchmarkSample) -> list[dict]:
    """Convert BenchmarkSample passages into the dict format that
    focused_qa_generate expects (content, chunk_id, meta)."""
    chunks = []
    for i, p in enumerate(sample.passages):
        chunks.append(
            {
                "content": p.text,
                "chunk_id": f"{p.id}::0",
                "document_id": p.id,
                "meta": {
                    "title": p.title,
                    "chunk_order_index": i,
                    "benchmark_passage_id": p.id,
                },
            }
        )
    return chunks


def _chunks_to_passage_ids(chunks: list[dict]) -> set[str]:
    """Extract original passage IDs from chunks that went through
    the focused_qa pipeline (may have been split into propositions)."""
    ids = set()
    for c in chunks:
        # Direct chunk_id like "title::0"
        cid = c.get("chunk_id", "")
        if "::" in cid:
            ids.add(cid.split("::")[0])
        # Also check meta
        meta = c.get("meta") or {}
        bid = meta.get("benchmark_passage_id")
        if bid:
            ids.add(bid)
        # document_id fallback
        did = c.get("document_id")
        if did:
            ids.add(did)
    return ids


# ─────────────────────────────────────────────────────────────────────
# Core execution
# ─────────────────────────────────────────────────────────────────────


async def select_passages(
    sample: BenchmarkSample,
    llm_func,
    llm_kwargs: dict | None = None,
) -> set[str]:
    """Use the LLM to select relevant passages from the pool.

    Returns set of passage IDs (titles) that the LLM deemed relevant.
    """
    llm_kwargs = llm_kwargs or {}
    context = _format_passages_for_selector(sample)
    user_prompt = (
        f"Question: {sample.question}\n\n"
        f"Candidate paragraphs:\n{context}\n\n"
        f"Which paragraphs are needed to answer the question? "
        f"Return JSON with selected_titles."
    )

    try:
        response = await llm_func(
            user_prompt,
            system_prompt=SELECTOR_SYSTEM_PROMPT,
            **llm_kwargs,
        )

        # Parse JSON from response
        selected = _parse_selector_response(response, sample)
        return selected

    except Exception as e:
        logger.warning(f"Selector LLM failed for {sample.id}: {e}")
        # Fallback: return all passage IDs
        return {p.id for p in sample.passages}


def _parse_selector_response(response: str, sample: BenchmarkSample) -> set[str]:
    """Extract selected passage titles from LLM response."""
    # Try JSON parse
    try:
        # Find JSON in response
        match = re.search(r"\{[^}]*\"selected_titles\"[^}]*\}", response, re.DOTALL)
        if match:
            data = json.loads(match.group())
            titles = data.get("selected_titles", [])
            # Map titles to passage IDs
            title_to_id = {p.title: p.id for p in sample.passages}
            return {title_to_id[t] for t in titles if t in title_to_id}
    except (json.JSONDecodeError, KeyError):
        pass

    # Fallback: find quoted titles in response
    all_titles = {p.title for p in sample.passages}
    found = set()
    for title in all_titles:
        if title.lower() in response.lower():
            title_to_id = {p.title: p.id for p in sample.passages}
            found.add(title_to_id[title])
    if found:
        return found

    # Last resort: return all
    logger.warning(f"Could not parse selector response for {sample.id}, using all passages")
    return {p.id for p in sample.passages}


async def answer_question(
    sample: BenchmarkSample,
    passage_ids: set[str] | None,
    llm_func,
    llm_kwargs: dict | None = None,
) -> str:
    """Use the LLM to answer a question given selected context.

    Args:
        sample: The benchmark sample.
        passage_ids: Which passages to include. None = all.
        llm_func: Async LLM function.
        llm_kwargs: Extra kwargs for the LLM.
    """
    llm_kwargs = llm_kwargs or {}
    context = _format_passages_for_prompt(sample, passage_ids)

    user_prompt = f"Context:\n{context}\n\nQuestion: {sample.question}\n\nAnswer:"

    try:
        response = await llm_func(
            user_prompt,
            system_prompt=QA_SYSTEM_PROMPT,
            **llm_kwargs,
        )
        # Clean up common LLM artifacts
        answer = response.strip()
        # Remove "Answer:" prefix if echoed
        if answer.lower().startswith("answer:"):
            answer = answer[7:].strip()

        # Interceptador Yes/No
        ans_lower = answer.lower().strip('.!?, \n"')
        if ans_lower in ("yes", "no"):
            return ans_lower
        if ans_lower.startswith("yes,"):
            return "yes"
        if ans_lower.startswith("no,"):
            return "no"

        # Clean score at the end that breaks the MS
        answer = answer.strip('.!?, "')
        return answer

    except Exception as e:
        logger.error(f"QA LLM failed for {sample.id}: {e}")
        return ""


# ─────────────────────────────────────────────────────────────────────
# PathRAG Pipeline condition — uses real reranker + focused_qa
# ─────────────────────────────────────────────────────────────────────


def _bridge_rescue(
    sample: BenchmarkSample,
    selected_ids: set[str],
    score_map: dict[str, float],
    max_passages: int,
    char_budget: int,
    accum_chars: int,
) -> tuple[set[str], int, list[str]]:
    """Rescue second-hop passages via title mentions in selected text.

    If a selected passage mentions the title of another candidate passage
    (case-insensitive), include that candidate even if its reranker score
    was low. This fixes classic multi-hop failures like:
      'Kiss and Tell (1945 film)' text mentions 'Shirley Temple' →
      the 'Shirley Temple' passage gets rescued.

    Returns:
        (updated selected_ids, updated accum_chars, list of rescued ids)
    """
    # Build text corpus from selected passages
    selected_text = ""
    for p in sample.passages:
        if p.id in selected_ids:
            selected_text += " " + p.text

    selected_text_lower = selected_text.lower()

    # NER-lite: extract capitalized multi-word entities from selected text
    # (catches names like "Shirley Temple", "Brian Doyle-Murray", etc.)
    entity_pattern = re.compile(
        r"\b([A-Z][a-z]+(?:\s+(?:[A-Z][a-z]+|of|the|de|van|von|del|la)){1,4})\b"
    )
    entities_in_selected = {
        m.group(0).lower() for m in entity_pattern.finditer(selected_text) if len(m.group(0)) >= 5
    }

    rescued = []
    for p in sample.passages:
        if p.id in selected_ids:
            continue
        if len(selected_ids) >= max_passages:
            break
        if accum_chars + len(p.text) > char_budget:
            continue
        title_lower = p.title.lower()
        # Check if this passage's title appears in selected passage text
        # OR matches an extracted entity name
        if len(p.title) >= 3 and (
            title_lower in selected_text_lower or title_lower in entities_in_selected
        ):
            selected_ids.add(p.id)
            accum_chars += len(p.text)
            rescued.append(p.id)

    return selected_ids, accum_chars, rescued


def _reverse_bridge_rescue(
    sample: BenchmarkSample,
    selected_ids: set[str],
    score_map: dict[str, float],
    max_passages: int,
    char_budget: int,
    accum_chars: int,
) -> tuple[set[str], int, list[str]]:
    """Rescue passages whose TEXT mentions titles of already-selected passages.

    This is the reverse direction of _bridge_rescue:
      - _bridge_rescue: selected text mentions candidate title → rescue candidate
      - _reverse_bridge_rescue: candidate text mentions selected title → rescue candidate

    This catches cases where a second-hop document references the first-hop
    entity but was ranked low because the query doesn't mention it directly.

    Returns:
        (updated selected_ids, updated accum_chars, list of rescued ids)
    """
    # Collect titles of already-selected passages
    selected_titles = []
    for p in sample.passages:
        if p.id in selected_ids:
            title = p.title.lower().strip()
            if len(title) >= 3:
                selected_titles.append(title)

    if not selected_titles:
        return selected_ids, accum_chars, []

    rescued = []
    for p in sample.passages:
        if p.id in selected_ids:
            continue
        if len(selected_ids) >= max_passages:
            break
        if accum_chars + len(p.text) > char_budget:
            continue
        # Check if this candidate's TEXT mentions any selected passage title
        text_lower = p.text.lower()
        if any(title in text_lower for title in selected_titles):
            selected_ids.add(p.id)
            accum_chars += len(p.text)
            rescued.append(p.id)

    return selected_ids, accum_chars, rescued


def _comparison_entity_rescue(
    sample: BenchmarkSample,
    selected_ids: set[str],
    score_map: dict[str, float],
    max_passages: int,
    char_budget: int,
    accum_chars: int,
) -> tuple[set[str], int, list[str]]:
    """Ensure both entities in comparison questions are included.

    For questions like 'Which X or Y had more members?', detect the
    compared entities by matching passage titles against the question,
    and include both even if one scored low.

    Returns:
        (updated selected_ids, updated accum_chars, list of rescued ids)
    """
    import re

    # Only activate for comparison-style questions
    comparison_markers = re.compile(
        r"\b(which|or|both|more|less|fewer|greater|higher|lower|larger|smaller|longer|shorter|older|younger|taller)\b",
        re.IGNORECASE,
    )
    if not comparison_markers.search(sample.question):
        return selected_ids, accum_chars, []

    question_lower = sample.question.lower()
    rescued = []
    for p in sample.passages:
        if p.id in selected_ids:
            continue
        if len(selected_ids) >= max_passages:
            break
        if accum_chars + len(p.text) > char_budget:
            continue
        # If the passage title appears in the question, it's a compared entity
        if p.title.lower() in question_lower and len(p.title) >= 3:
            selected_ids.add(p.id)
            accum_chars += len(p.text)
            rescued.append(p.id)

    return selected_ids, accum_chars, rescued


async def evaluate_pathrag_pipeline(
    sample: BenchmarkSample,
    llm_func,
    pipeline_config: dict,
) -> tuple[str, set[str], list[dict]]:
    """Run PathRAG's multi-hop aware reranker pipeline on benchmark passages.

    Pipeline:
    1. Score all passages with Qwen reranker API
    2. Select top-K by reranker score (respecting char budget)
    3. Bridge rescue: if a selected passage mentions the title of
       another candidate, include it (fixes multi-hop gaps)
    4. Comparison entity rescue: for comparison questions, ensure both
       compared entities are included
    5. Answer with clean English QA prompt

    Args:
        pipeline_config: Dict with api_key, reranker model settings, etc.

    Returns:
        (answer, selected_passage_ids, trace)
    """
    import time as _t

    from pathyderm.generation.focused_qa_engine import qwen_rerank

    trace: list[dict] = []

    # 1. Build document texts for reranker
    docs_text = []
    for p in sample.passages:
        docs_text.append(f"[{p.title}]\n{p.text}")

    # 2. Score with Qwen reranker
    t0 = _t.time()
    scores = await qwen_rerank(
        sample.question,
        docs_text,
        pipeline_config.get("api_reranker_api_key") or pipeline_config.get("api_key", ""),
        model=pipeline_config.get("api_reranker_model", "Qwen/Qwen3-Reranker-4B"),
        base_url=pipeline_config.get("api_reranker_base_url"),
    )
    rerank_ms = int((_t.time() - t0) * 1000)

    # Config
    char_budget = pipeline_config.get("char_budget", 8000)
    min_passages = pipeline_config.get("min_passages", 2)
    max_passages = pipeline_config.get("max_passages", 6)
    score_threshold = pipeline_config.get("score_threshold", 0.01)
    enable_bridge = pipeline_config.get("bridge_rescue", True)
    enable_comparison = pipeline_config.get("comparison_entity_rescue", True)

    # 3. Select passages by reranker score
    if scores and len(scores) == len(sample.passages):
        score_map = {p.id: s for p, s in zip(sample.passages, scores, strict=False)}

        # Rank by score descending
        ranked = sorted(
            zip(sample.passages, scores, strict=False),
            key=lambda x: x[1],
            reverse=True,
        )

        # Score gap detection: stop when score drops sharply relative
        # to the previous passage. This naturally finds the cluster
        # boundary (e.g., 0.99, 0.97, | gap | 0.12, 0.05).
        gap_threshold = pipeline_config.get("score_gap_threshold", 0.5)

        selected_ids = set()
        accum_chars = 0
        prev_score = None
        for passage, score in ranked:
            if len(selected_ids) >= min_passages and accum_chars + len(passage.text) > char_budget:
                break
            if len(selected_ids) >= max_passages:
                break
            if score < score_threshold and len(selected_ids) >= min_passages:
                break
            # Score gap detection: if score drops more than gap_threshold
            # relative to the previous score, stop (after min_passages met)
            if prev_score is not None and len(selected_ids) >= min_passages:
                relative_drop = (prev_score - score) / max(prev_score, 1e-9)
                if relative_drop > gap_threshold:
                    break
            selected_ids.add(passage.id)
            accum_chars += len(passage.text)
            prev_score = score

        trace.append(
            {
                "module": "qwen_reranker",
                "latency_ms": rerank_ms,
                "scores": {
                    p.id: round(s, 4) for p, s in zip(sample.passages, scores, strict=False)
                },
                "selected_by_score": list(selected_ids),
                "num_selected": len(selected_ids),
                "gap_threshold": gap_threshold,
            }
        )

        # 4. Bridge rescue — multi-hop title-based rescue
        bridge_rescued = []
        if enable_bridge:
            selected_ids, accum_chars, bridge_rescued = _bridge_rescue(
                sample,
                selected_ids,
                score_map,
                max_passages,
                char_budget,
                accum_chars,
            )

        # 5. Comparison entity rescue
        comparison_rescued = []
        if enable_comparison:
            selected_ids, accum_chars, comparison_rescued = _comparison_entity_rescue(
                sample,
                selected_ids,
                score_map,
                max_passages,
                char_budget,
                accum_chars,
            )

        trace.append(
            {
                "module": "multi_hop_rescue",
                "bridge_rescued": bridge_rescued,
                "comparison_rescued": comparison_rescued,
                "final_selected": list(selected_ids),
                "final_num_selected": len(selected_ids),
                "accum_chars": accum_chars,
                "char_budget": char_budget,
            }
        )
    else:
        # Reranker failed — fallback to all passages
        logger.warning(f"Reranker returned invalid scores for {sample.id}, using all")
        selected_ids = {p.id for p in sample.passages}
        trace.append({"module": "qwen_reranker", "error": "invalid_scores"})

    # 6. Answer with clean English QA prompt (same as retrieved_only)
    answer = await answer_question(sample, selected_ids, llm_func)

    return answer, selected_ids, trace


# ─────────────────────────────────────────────────────────────────────
# High-level: evaluate one sample under one condition
# ─────────────────────────────────────────────────────────────────────


async def evaluate_sample(
    sample: BenchmarkSample,
    condition: str,
    llm_func,
    llm_kwargs: dict | None = None,
    pipeline_config: dict | None = None,
    trace_dir: str | None = None,
) -> SampleResult:
    """Evaluate a single sample under a specific condition.

    Args:
        condition: One of 'full_context', 'retrieved_only', 'gold_only',
            'pathrag_pipeline'.
        pipeline_config: Required for 'pathrag_pipeline' condition.
            Dict with api_key, reranker model settings, etc.
        trace_dir: Optional directory to persist per-sample traces
            as JSONL for post-hoc analysis.
    """
    start = time.time()

    if condition == "full_context":
        # All passages (gold + distractors) → LLM
        passage_ids = None
        retrieved_ids: list[str] = [p.id for p in sample.passages]
        predicted_sp: list[tuple[str, int]] = []

        answer = await answer_question(sample, passage_ids, llm_func, llm_kwargs)

    elif condition == "retrieved_only":
        # LLM selects passages, then answers with those
        selected = await select_passages(sample, llm_func, llm_kwargs)
        retrieved_ids = list(selected)

        # Build predicted supporting facts from selected passages
        predicted_sp = []
        for p in sample.passages:
            if p.id in selected:
                for si in range(len(p.sentences)):
                    predicted_sp.append((p.title, si))

        answer = await answer_question(sample, selected, llm_func, llm_kwargs)

    elif condition == "gold_only":
        # Oracle: only gold passages → LLM
        passage_ids = sample.gold_passage_ids
        retrieved_ids = list(passage_ids)
        predicted_sp = list(sample.gold_facts)

        answer = await answer_question(sample, passage_ids, llm_func, llm_kwargs)

    elif condition == "pathrag_pipeline":
        # Real PathRAG pipeline: reranker + multi-hop rescue
        if not pipeline_config:
            raise ValueError("pipeline_config required for pathrag_pipeline condition")

        answer, selected_ids, trace = await evaluate_pathrag_pipeline(
            sample, llm_func, pipeline_config
        )
        retrieved_ids = list(selected_ids)

        # Build predicted supporting facts from selected passages
        predicted_sp = []
        for p in sample.passages:
            if p.id in selected_ids:
                for si in range(len(p.sentences)):
                    predicted_sp.append((p.title, si))

    else:
        raise ValueError(f"Unknown condition: {condition}")

    elapsed_ms = int((time.time() - start) * 1000)

    # --- Score ---
    scores = score_sample(
        prediction=answer,
        ground_truth=sample.answer,
        retrieved_ids=set(retrieved_ids) if retrieved_ids else None,
        gold_passage_ids=sample.gold_passage_ids if sample.gold_passage_ids else None,
        predicted_sp=predicted_sp if predicted_sp and sample.gold_facts else None,
        gold_sp=sample.gold_facts if sample.gold_facts else None,
    )

    result = SampleResult(
        sample_id=sample.id,
        condition=condition,
        generated_answer=answer,
        retrieved_passage_ids=retrieved_ids,
        predicted_sp=predicted_sp,
        elapsed_ms=elapsed_ms,
        em=scores.get("em", 0.0),
        f1=scores.get("f1", 0.0),
        ans_precision=scores.get("ans_precision", 0.0),
        ans_recall=scores.get("ans_recall", 0.0),
        passage_precision=scores.get("passage_precision", 0.0),
        passage_recall=scores.get("passage_recall", 0.0),
        passage_f1=scores.get("passage_f1", 0.0),
        num_retrieved=scores.get("num_retrieved", len(retrieved_ids)),
        sp_em=scores.get("sp_em", 0.0),
        sp_f1=scores.get("sp_f1", 0.0),
        sp_precision=scores.get("sp_precision", 0.0),
        sp_recall=scores.get("sp_recall", 0.0),
        joint_em=scores.get("joint_em", 0.0),
        joint_f1=scores.get("joint_f1", 0.0),
        joint_precision=scores.get("joint_precision", 0.0),
        joint_recall=scores.get("joint_recall", 0.0),
    )

    # --- Persist per-sample trace for forensic analysis ---
    if trace_dir and condition == "pathrag_pipeline":
        import json
        import os

        os.makedirs(trace_dir, exist_ok=True)
        trace_record = {
            "sample_id": sample.id,
            "question": sample.question,
            "gold_answer": sample.answer,
            "predicted_answer": answer,
            "em": result.em,
            "f1": result.f1,
            "gold_passage_ids": list(sample.gold_passage_ids),
            "retrieved_passage_ids": retrieved_ids,
            "elapsed_ms": elapsed_ms,
            "trace": trace,
        }
        trace_path = os.path.join(trace_dir, "traces.jsonl")
        with open(trace_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(trace_record, ensure_ascii=False) + "\n")

    return result

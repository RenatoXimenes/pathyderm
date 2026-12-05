"""
LLM-as-a-Judge evaluator for the UltraDomain benchmark.

Replicates the 5-dimension evaluation from PathRAG/LightRAG:
Comprehensiveness, Diversity, Logicality, Relevance, Coherence.
"""

import json
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

JUDGE_SYSTEM_PROMPT = """You are an impartial judge evaluating the quality of two answers to a question based on a provided context.

You must evaluate the answers across 5 dimensions:
1. Comprehensiveness: How much detail does the answer provide? Does it cover all aspects of the question?
2. Diversity: Does the answer provide different perspectives or angles on the topic?
3. Logicality: Is the answer logically sound and well-reasoned?
4. Relevance: Is the answer directly addressing the question without unnecessary tangents?
5. Coherence: Is the answer well-structured, easy to read, and flow logically?

For each dimension, declare a winner ("Answer 1", "Answer 2", or "Tie") and provide a brief justification.

Return ONLY a valid JSON object in the following format:
{
  "Comprehensiveness": {"winner": "Answer 1", "justification": "..."},
  "Diversity": {"winner": "Tie", "justification": "..."},
  "Logicality": {"winner": "Answer 2", "justification": "..."},
  "Relevance": {"winner": "Answer 1", "justification": "..."},
  "Coherence": {"winner": "Answer 2", "justification": "..."}
}
"""


def _build_judge_prompt(question: str, context: str, answer1: str, answer2: str) -> str:
    return f"""Context:
{context}

Question:
{question}

Answer 1:
{answer1}

Answer 2:
{answer2}

Evaluate the two answers across the 5 dimensions. Output ONLY valid JSON.
"""


async def evaluate_pairwise(
    llm_func: Callable[[str, str], Awaitable[str]],
    question: str,
    context: str,
    answer1: str,
    answer2: str,
) -> dict:
    """Run LLM-as-a-judge to compare two answers.

    Returns:
        Dict mapping dimension name to 'Answer 1', 'Answer 2', or 'Tie'.
    """
    prompt = _build_judge_prompt(question, context, answer1, answer2)

    try:
        response = await llm_func(prompt, system_prompt=JUDGE_SYSTEM_PROMPT)

        # Clean potential markdown wrapping
        response = response.strip()
        if response.startswith("```json"):
            response = response[7:]
        if response.startswith("```"):
            response = response[3:]
        if response.endswith("```"):
            response = response[:-3]

        result = json.loads(response.strip())

        # Normalize winners
        normalized = {}
        for dim in ["Comprehensiveness", "Diversity", "Logicality", "Relevance", "Coherence"]:
            val = result.get(dim, {}).get("winner", "Tie").strip().lower()
            if "1" in val:
                normalized[dim] = "Answer 1"
            elif "2" in val:
                normalized[dim] = "Answer 2"
            else:
                normalized[dim] = "Tie"

        return normalized
    except Exception as e:
        logger.error(f"LLM Judge failed: {e}")
        # Default to Tie on failure
        return dict.fromkeys(
            ["Comprehensiveness", "Diversity", "Logicality", "Relevance", "Coherence"], "Tie"
        )

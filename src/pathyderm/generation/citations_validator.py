"""
Citation validator v2 — validates [E0]/[E1] vs the evidence pack via the dispatcher.

Replaces `pathrag.core.engine.query.citation_validator` (legacy, 376 lines)
and `pathrag.core.engine.orchestrator.citefix_pipeline` (legacy, 484 lines).

Ensures that every [Ei] in the answer text:
1. Exists in the evidence pack
2. The source content actually supports the cited snippet (LLM-as-judge)
3. No hallucinated citation or out-of-range number
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass

from pathyderm.llm import dispatch
from pathyderm.observability import current_trace_id, new_trace_id
from pathyderm.schemas.citation import Citation, SourceSpan
from pathyderm.schemas.llm import LLMRequest, Message, MessageRole

logger = logging.getLogger(__name__)


# Match evidence labels such as [E0], [E1], and [E12].
_CITATION_PATTERN = re.compile(r"\[E(\d+)\]")


@dataclass(frozen=True)
class ValidationResult:
    """Result of validation of citations of a response."""

    is_valid: bool
    valid_citations: list[Citation]
    invalid_labels: list[str]  # ex: ["E5", "E99"] (does not exist in pack)
    unsupported_labels: list[str]  # ex: ["E2"] (exists but does not support content)
    issues: list[str]  # human messages


def extract_citation_labels(text: str) -> list[str]:
    """Extracts [E0], [E1], etc. from the text. Returns unique labels in order."""
    seen: set[str] = set()
    out: list[str] = []
    for m in _CITATION_PATTERN.finditer(text):
        label = f"E{m.group(1)}"
        if label not in seen:
            seen.add(label)
            out.append(label)
    return out


def validate_citation_existence(
    text: str, evidence_pack: list[SourceSpan]
) -> tuple[list[str], list[str]]:
    """Syntactic validation: does each [Ei] point to a valid pack index?

    Returns:
        (valid_labels, invalid_labels) — labels present in the text.
    """
    pack_size = len(evidence_pack)
    labels = extract_citation_labels(text)
    valid: list[str] = []
    invalid: list[str] = []
    for label in labels:
        idx = int(label[1:])
        if 0 <= idx < pack_size:
            valid.append(label)
        else:
            invalid.append(label)
    return valid, invalid


_JUDGE_PROMPT_TEMPLATE = """\
You are a citation validator. The user's question was answered with the text below,
which cites evidence using labels [E0], [E1], etc. For each citation, verify:
- The cited evidence actually supports the claim near it.
- The label refers to the correct piece of evidence.

Evidence pack:
{evidence_pack}

Answer text:
{answer_text}

Return JSON:
{{
  "supported": ["E0", "E1"],     // labels that ARE supported by the evidence
  "unsupported": ["E2"],         // labels that appear but are not supported
  "issues": ["short reason for E2 if applicable"]
}}
"""


def _format_evidence_pack(evidence_pack: list[SourceSpan]) -> str:
    """Format the evidence for the LLM judge."""
    lines = []
    for i, span in enumerate(evidence_pack):
        snippet = span.text.replace("\n", " ")[:300]
        lines.append(f"[E{i}] {snippet}")
    return "\n\n".join(lines)


async def validate_citations(
    answer_text: str,
    evidence_pack: list[SourceSpan],
    trace_id: str | None = None,
    use_llm_judge: bool = True,
) -> ValidationResult:
    """Validate citations [Ei] in answer_text against evidence_pack.

    Args:
        answer_text: response text generated
        evidence_pack: list of SourceSpan (in the order [E0], [E1], ...)
        trace_id: traceability
        use_llm_judge: if True, validates semantically via LLM (expensive);
                       if False, only syntactic validation (range index)

    Returns:
        ValidationResult with lists of valid, invalid, and unsupported labels.
    """
    valid_labels, invalid_labels = validate_citation_existence(answer_text, evidence_pack)

    issues: list[str] = []
    for label in invalid_labels:
        issues.append(
            f"{label}: index out of the evidence pack (pack has {len(evidence_pack)} items)"
        )

    # Resolve Citation objects for valid labels
    valid_citations = [
        Citation(
            label=f"[{label}]",
            source_span=evidence_pack[int(label[1:])],
            confidence=1.0,
        )
        for label in valid_labels
    ]

    unsupported_labels: list[str] = []

    if use_llm_judge and valid_labels:
        try:
            request = LLMRequest(
                role="citation_validator",
                setting_used="citation_validator_model",
                messages=[
                    Message(
                        role=MessageRole.SYSTEM,
                        content="You are a strict citation validator. Always respond with valid JSON.",
                    ),
                    Message(
                        role=MessageRole.USER,
                        content=_JUDGE_PROMPT_TEMPLATE.format(
                            evidence_pack=_format_evidence_pack(evidence_pack),
                            answer_text=answer_text,
                        ),
                    ),
                ],
                temperature=0.0,
                trace_id=trace_id or current_trace_id() or new_trace_id(),
                metadata={"pack_size": str(len(evidence_pack))},
            )
            response = await dispatch(request)
            parsed = _parse_judge_response(response.text or "")
            unsupported_labels = parsed.get("unsupported", [])
            issues.extend(parsed.get("issues", []))

            # Low confidence mark for unsupported
            valid_citations = [
                Citation(
                    label=c.label,
                    source_span=c.source_span,
                    confidence=0.3 if c.label.strip("[]") in unsupported_labels else 1.0,
                )
                for c in valid_citations
            ]
        except Exception as exc:
            logger.warning("citation_validator: judge failed (%s); skipping semantic check", exc)
            issues.append(f"semantic check failed: {type(exc).__name__}")

    is_valid = (not invalid_labels) and (not unsupported_labels)
    return ValidationResult(
        is_valid=is_valid,
        valid_citations=valid_citations,
        invalid_labels=invalid_labels,
        unsupported_labels=unsupported_labels,
        issues=issues,
    )


def _parse_judge_response(raw: str) -> dict:
    """Parse JSON of the judge. Returns {} if failed."""
    try:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if not match:
            return {}
        return json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}

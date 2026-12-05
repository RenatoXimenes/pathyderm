"""
Extractive synthesizer v2 — uses the new dispatcher (Pathyderm v5).

Version **minimalist and focused** which partially replaces
`pathrag.core.engine.query.focused_qa_engine` (legado, 2483 lines, 58 functions).

This version covers the main path:
1. Receives question + list of recovered chunks
2. Monta evidence pack com labels [E0]/[E1]/...
3. Call LLM via dispatcher to synthesize response
4. Returns `GeneratedAnswer` with validated quotes

DO NOT cover (delegated to other modules / PR A):
- Reranking (vai em pathrag.retrieval.rerank)
- Multi-strategy fallbacks (there were 5 strategies in legacy; YAGNI)
- Repetition guard / loop detection (vai em pathrag.generation.guards)
- L2 second-pass merge (goes on pathrag.generation.synthesis_second_pass)

The complete decomposition of the 2483-line monolith is real PR A.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable

from pathyderm.generation.citations_validator import validate_citations
from pathyderm.llm import dispatch
from pathyderm.observability import current_trace_id, new_trace_id
from pathyderm.schemas.chunk import RetrievedChunk
from pathyderm.schemas.citation import SourceSpan
from pathyderm.schemas.generation import GeneratedAnswer
from pathyderm.schemas.llm import LLMRequest, Message, MessageRole

logger = logging.getLogger(__name__)


_SYNTHESIS_PROMPT = """\
Você é um assistente que responde APENAS com base nas evidências fornecidas.

Regras absolutas:
- Cite a fonte de cada afirmação usando [E0], [E1], etc. correspondendo aos números abaixo.
- Se a resposta não estiver nas evidências, responda exatamente: "Informação não consta nas evidências fornecidas."
- NÃO use conhecimento externo. NÃO invente fontes.
- Mantenha resposta concisa e direta.

Evidências:
{evidence_pack}

Pergunta do usuário:
{question}

Resposta (com citações):"""


def build_evidence_pack(chunks: Iterable[RetrievedChunk]) -> tuple[str, list[SourceSpan]]:
    """Mount evidence textual pack + ordered SourceSpan list.

    Returns:
        (formatted_text, source_spans): text formatted for prompt + spans
                                         aligned (index = label [Hey]).
    """
    chunks_list = list(chunks)
    spans: list[SourceSpan] = []
    lines: list[str] = []

    for i, chunk in enumerate(chunks_list):
        snippet = chunk.text.replace("\n", " ").strip()
        if len(snippet) > 800:
            snippet = snippet[:800] + "..."
        lines.append(f"[E{i}] {snippet}")
        spans.append(
            SourceSpan(
                chunk_id=chunk.chunk_id,
                document_id=chunk.document_id,
                start=0,
                end=len(chunk.text),
                text=chunk.text,
                page_number=chunk.page_number,
            )
        )

    return "\n\n".join(lines), spans


async def synthesize_answer(
    question: str,
    chunks: list[RetrievedChunk],
    trace_id: str | None = None,
    validate_after: bool = True,
) -> GeneratedAnswer:
    """Synthesizes response from recovered chunks.

    Args:
        question: user question
        Chunks: recovered Chunks (top-K, already reranked)
        trace_id: rastreabilidade
        validate_after: wheel quote validator after (default True)

    Returns:
        GeneratedAnswer with text, validated citations, confidence.

    Raises:
        ValueError: if chunks empty (there's nothing to answer for)
    """
    if not chunks:
        raise ValueError("synthesize_answer: lista de chunks vazia")
    if not question.strip():
        raise ValueError("synthesize_answer: question vazia")

    evidence_text, spans = build_evidence_pack(chunks)
    tid = trace_id or current_trace_id() or new_trace_id()

    prompt = _SYNTHESIS_PROMPT.format(
        evidence_pack=evidence_text,
        question=question.strip(),
    )

    request = LLMRequest(
        role="synthesis",
        setting_used="synthesis_model",
        messages=[
            Message(
                role=MessageRole.SYSTEM,
                content=(
                    "You are an extractive QA assistant. Always cite sources using [Eᵢ]. "
                    "Never invent. If unknown, say so."
                ),
            ),
            Message(role=MessageRole.USER, content=prompt),
        ],
        temperature=0.0,
        trace_id=tid,
        metadata={
            "n_chunks": str(len(chunks)),
            "question_length": str(len(question)),
        },
    )

    response = await dispatch(request)
    text = (response.text or "").strip()

    abstained = (
        "informação não consta" in text.lower() or "não consta nas evidências" in text.lower()
    )

    citations = []
    confidence = 1.0
    if validate_after and not abstained:
        try:
            validation = await validate_citations(text, spans, trace_id=tid)
            citations = validation.valid_citations
            if not validation.is_valid:
                confidence *= 0.5
                logger.warning(
                    "synthesis: citation validation failed; issues: %s",
                    validation.issues,
                )
        except Exception as exc:
            logger.warning("synthesis: citation validation skipped (%s)", exc)
            confidence *= 0.7

    logger.info(
        "synthesis: question=%r chunks=%d → answer=%r [tokens=%d/%d, %dms, abstained=%s]",
        question[:60],
        len(chunks),
        text[:60],
        response.input_tokens,
        response.output_tokens,
        response.latency_ms,
        abstained,
    )

    return GeneratedAnswer(
        text=text,
        citations=citations,
        confidence=confidence,
        abstained=abstained,
        trace_id=tid,
        metadata={
            "model": response.model,
            "provider": response.provider,
            "input_tokens": str(response.input_tokens),
            "output_tokens": str(response.output_tokens),
            "latency_ms": str(response.latency_ms),
        },
    )

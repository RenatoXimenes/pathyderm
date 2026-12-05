"""
[Slice 14] Post-Loop Processing — Extracted from agent_engine.py (Strangler Fig)

Responsible for all post-loop processing of the agentic engine:
- Recovery fallback (via recovery_handler.py)
- Context emission (via context_emitter.py)
- CiteFix v2 validation pipeline
- RAGFlow deterministic citation injection
- Citation LLM fallback
- True final citations assembly
- Token streaming
- Meta/Profiler emission
- SafetyNet (AutoMemory persist + mark_completed)
- Telemetry recording
- EventBus session_end
"""

import asyncio
import json
import logging
import re
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from typing import Any

from .context_emitter import build_real_context

agent_logger = logging.getLogger("PathRAG_Agent")


@dataclass
class PostLoopContext:
    """Context required to run post-loop."""

    # Core state
    final_answer: str
    final_citations: list
    final_confidence: float
    iteration: int
    effective_max_iterations: int
    messages: list
    corrections: Any  # bool or list — tracks if citation_fix was emitted

    # Services
    client: Any
    memory: Any
    rag_instance: Any
    model_name: str
    query: str
    namespace: str
    thread_uuid: str

    # Profiler
    _ae_time: Any
    _ae_t0: float
    total_start_time: float
    profiler_timeline: list
    profiler_totals: dict
    _prof_start: Any  # callable
    _prof_end: Any  # callable
    _build_completion_args: Any  # callable

    # Services
    session_persistence: Any = None
    event_bus: Any = None

    # Imports from utils
    _TOOL_CALL_PATTERN: Any = None
    _resolve_evidence_ids: Any = None
    log_citation_event: Any = None
    summarize_registry: Any = None
    summarize_source_item: Any = None

    # Abstain reason — when caller detected contaminated loop (e.g. semantic
    # doom). Recovery pula fallbacks and generates honest abstention.
    abstain_reason: str | None = None

    # Global config — used by citefix_pipeline (fallback LLM reads
    # _est_params_b to decide skip in small models). Default None
    # maintains compatibility with old callers; when omitted, the
    # fallback ends silent (AttributeError deleted below).
    global_config: dict | None = None


async def execute_post_loop(ctx: PostLoopContext) -> AsyncGenerator[str, None]:
    """
    Performs all post-loop processing of the agentic engine.
    Emitt NDJSON yelds for frontend.
    """
    import time

    final_answer = ctx.final_answer
    final_citations = ctx.final_citations
    final_confidence = ctx.final_confidence
    memory = ctx.memory
    corrections = ctx.corrections

    # 1. Recovery fallback
    if not final_answer:
        from pathyderm.agents.recovery_handler import execute_recovery_sequence

        final_answer, final_citations, final_confidence = await execute_recovery_sequence(
            final_answer=final_answer,
            client=ctx.client,
            messages=ctx.messages,
            model_name=ctx.model_name,
            memory=memory,
            query=ctx.query,
            _build_completion_args=ctx._build_completion_args,
            _prof_start=ctx._prof_start,
            _prof_end=ctx._prof_end,
            agent_logger=agent_logger,
            _ae_time=ctx._ae_time,
            abstain_reason=ctx.abstain_reason,
        )

    # 2. Agent done yield
    yield (
        json.dumps(
            {
                "type": "thinking",
                "step": {
                    "id": "agent_done",
                    "type": "action",
                    "title": "Agente finalizou",
                    "status": "success",
                    "items": [],
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )

    # 3. Build real_context
    total_elapsed = round(time.time() - ctx.total_start_time, 3)
    retrieved_data = memory.scratchpad.get("retrieved_context_data", {})
    real_context = build_real_context(retrieved_data, final_answer, final_citations)

    agent_logger.info(
        f"[⏱ ContextEmit] Emitindo {len(real_context)} sources. IDs: {[r.get('id') for r in real_context]}"
    )
    if ctx.log_citation_event:
        ctx.log_citation_event(
            "context_emit_ready",
            source_count=len(real_context),
            sources=[ctx.summarize_source_item(item) for item in real_context[:30]]
            if ctx.summarize_source_item
            else [],
            final_citations=final_citations,
            final_answer_preview=final_answer,
        )
    yield (json.dumps({"type": "context", "data": real_context}, ensure_ascii=False) + "\n")

    # 4. [Slice 35] CiteFix Pipeline complete (validation + RAGFlow + LLM fallback) extracted for citefix_pipeline.py
    from pathyderm.generation.citefix_pipeline import run_citefix_pipeline

    _cfp_out: dict = {}
    async for _cfp_chunk in run_citefix_pipeline(
        ctx=ctx,
        final_answer=final_answer,
        real_context=real_context,
        memory=memory,
        corrections=corrections,
        out=_cfp_out,
    ):
        yield _cfp_chunk
    final_answer = _cfp_out["final_answer"]
    corrections = _cfp_out["corrections"]

    # 5. Total elapsed time
    _ae_total = ctx._ae_time.time() - ctx._ae_t0
    agent_logger.info(
        f"[Agent Loop] TOTAL: {_ae_total:.2f}s, "
        f"iterations={ctx.iteration}, "
        f"max_iterations={ctx.effective_max_iterations}, "
        f"final_answer_len={len(final_answer) if final_answer else 0} chars"
    )

    # 6. True final citations assembly
    true_final_citations = []
    final_inline_ids = set(re.findall(r"\[(?:id_doc:\s*)?([^|\]]+)", final_answer))
    for cid in final_inline_ids:
        item = next(
            (
                r
                for r in real_context
                if cid
                in [
                    str(r.get("id", "")),
                    str(r.get("document_id", "")),
                    str(r.get("original_uuid", "")),
                    str(r.get("full_doc_id", "")),
                ]
            ),
            None,
        )
        if item:
            true_final_citations.append(
                {
                    "id": cid,
                    "document_id": cid,
                    "filename": item.get("filename") or item.get("source") or "Documento",
                    "source": item.get("filename") or item.get("source") or "Documento",
                    "score": 1.0,
                }
            )

    # 7. Token streaming — ALWAYS issues tokens for the frontend to render the answer.
    # Before, when corrections=True (citation_fix issued), tokens were jumped
    # And the answer was stuck in the "thinking" balloon indefinitely because
    # o frontend depende de token events para transicionar isThinking → false.
    if ctx._TOOL_CALL_PATTERN:
        final_answer = ctx._TOOL_CALL_PATTERN.sub("", final_answer).strip()
    final_answer = re.sub(
        r"⚠️\s*\*?\[Afirmação sem citação verificada\]\*?\s*",
        "",
        final_answer,
    ).strip()
    final_answer = re.sub(r"\[\s*\]\s*", "", final_answer).strip()

    # Sanitizes escape literal sequences ('\\n') that small models generate
    # instead of real newlines. Defense in the emission layer to cover
    # all paths (submit, leaked answer, recovery).
    if "\\n" in final_answer:
        final_answer = final_answer.replace("\\n", "\n")

    # Strip agent internal reasoning (Devil's Advocate, validation phases)
    # which may have leaked as an answer via recovery_handler or Leaked Answer.
    from pathyderm.agents.utils import _strip_reasoning_preamble

    final_answer = _strip_reasoning_preamble(final_answer)
    if not final_answer:
        final_answer = (
            "Não foi possível gerar uma resposta limpa. "
            "O agente coletou informações, mas o raciocínio interno "
            "vazou como resposta. Tente reformular a pergunta."
        )

    for i in range(0, len(final_answer), 20):
        yield (
            json.dumps(
                {"type": "token", "content": final_answer[i : i + 20]},
                ensure_ascii=False,
            )
            + "\n"
        )

    # 8. Meta/Profiler emission
    yield (
        json.dumps(
            {
                "type": "meta",
                "data": {
                    "agent_mode": True,
                    "mode": "agent_runtime",
                    "iterations": ctx.iteration,
                    "confidence": final_confidence,
                    "citations": true_final_citations,
                    "scratchpad": memory.scratchpad,
                    "llm_model": ctx.model_name,
                    "profiler": {
                        "total_elapsed_s": _ae_total,
                        "timeline": ctx.profiler_timeline,
                        "totals_by_category": ctx.profiler_totals,
                    },
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )

    # 9. SafetyNet — closing the active session is independent of memory content.
    # We always mark_completed; the namespace memory write below is conditional
    # on having something worth saving (facts OR valid IDs).
    if ctx.session_persistence:
        try:
            await asyncio.to_thread(ctx.session_persistence.mark_completed, ctx.thread_uuid)
        except Exception as _sn_mc_e:
            agent_logger.warning(f"[SafetyNet] mark_completed falhou: {_sn_mc_e}")

        try:
            _facts_raw = memory.scratchpad.get("discovered_facts", [])
            _facts_to_save = []
            for _fs in _facts_raw:
                _fsc = re.sub(r"\s*\[E\d+(?:(?:,\s*E\d+)*|(?:\|[^\]]+)?)\]", "", str(_fs)).strip()
                _fsc = re.sub(r"\s*\[id_doc:[^\]]+\]", "", _fsc).strip()
                _fsc = re.sub(r"\s*\[[^\]]*\(doc-\d+\)\]", "", _fsc).strip()
                # Strip internal line markers: [ln:486], [ln:142-147], [pag:5|ln:143]
                _fsc = re.sub(
                    r"\s*\[(?:ln:\d+(?:-\d+)?|pag:\d+(?:\|ln:\d+(?:-\d+)?)?)\]", "", _fsc
                ).strip()
                if _fsc:
                    _facts_to_save.append(_fsc)
            _ids_raw = memory.scratchpad.get("valid_document_ids", [])
            _ids_to_save = [vid for vid in _ids_raw if vid and not str(vid).strip().isdigit()]
            if _facts_to_save or _ids_to_save:
                await asyncio.to_thread(
                    ctx.session_persistence.save_namespace_memory,
                    ctx.namespace,
                    _facts_to_save,
                    _ids_to_save,
                )
                agent_logger.info(
                    f"[AutoMemory SafetyNet] {len(_facts_to_save)} fatos e "
                    f"{len(_ids_to_save)} IDs persistidos no namespace '{ctx.namespace}'"
                )
        except Exception as _sn_e:
            agent_logger.warning(f"[AutoMemory SafetyNet] Falha: {_sn_e}")

    # 10. Telemetry
    try:
        from pathyderm.observability.otel import record_response_time

        record_response_time(_ae_total, ctx.namespace)
    except Exception:
        pass

    # 11. EventBus session_end
    if ctx.event_bus:
        ctx.event_bus.emit(
            "session_end",
            {
                "thread_uuid": ctx.thread_uuid,
                "status": "completed",
                "iterations": ctx.iteration,
            },
        )

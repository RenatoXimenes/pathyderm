"""
[Slice 24] Submit Answer Pipeline — Extracted from agent_engine.py (Strangler Fig)

Linear post-submit_answer validation pipeline (before break that would close the
action loop). 5 phases, each can reinject the turn to retry, apply
Abstention or approval

    Phase 0 — Devil's Advocate (Programmed Devil's Lawyer)
        Intercepta submit premature and force review. Passes on only
        If memory hasn't fired the flag.

    Fase 1 — Ground Truth Validation + L3 Re-routing
        It detects contradictions with facts already discovered
        reinjects correction message (L3 re-route).

    Fase 2 — Sanitize + Validate Citations
        Solve evidence tokens in source_registry, detects hallucinated IDs.

    Fase 3 — Violations branching:
        • iteration < max_iterations - 1 → Active Rejection (retry with reinjected error)
        • iteration==max_iterations - 1 → Active Abstention (strip tags + mark paragraphs)
        • when validation passes, set submit_answer_found = True

    Fase 4 — L4 Actor-Critic + Confidence Gate
        If critical model blocks or confidence < threshold, reverts to retry.

    Stage 5 — synchronize inline citations and emit the final-answer event.

Contrato async generator com out-dict:
    out["final_answer"]: str (possibly mutated)
    out["final_citations"]: list
    out["final_confidence"]: float
    out["submit_answer_found"]: bool
    out["transition_reason"]: str (may have been overwritten)
"""

import json
import logging
import re
from collections.abc import AsyncGenerator
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


async def run_submit_pipeline(
    submit_tc_info: tuple,
    memory: Any,
    global_config: dict,
    iteration: int,
    effective_max_iterations: int,
    max_iterations: int,
    messages: list,
    tool_results_list: list,
    temp_model_func,
    original_query: str,
    transition_reason: str,
    log_citation_event,
    extract_inline_citation_tokens,
    out: dict,
) -> AsyncGenerator[str, None]:
    """Run the submit_answer validation pipeline. Yields NDJSON strokes."""
    from pathyderm.generation.post_processor import (
        build_devils_advocate_response,
        build_l3_reroute_response,
        check_confidence_gate,
        collect_valid_ids,
        run_actor_critic,
        run_ground_truth_validation,
        sanitize_final_answer,
        should_trigger_devils_advocate,
        sync_inline_citations,
        validate_citations,
    )

    tc, t_args = submit_tc_info
    final_answer: str = ""
    final_citations: list = []
    final_confidence: float = 0.5
    submit_answer_found = False

    # --- Fase 0: Devil's Advocate ---
    # Skip to small models — turns hallucination amplifier in <2B
    _est_params_b = float(global_config.get("_est_params_b", 0) or 0)
    if should_trigger_devils_advocate(memory, iteration, t_args, _est_params_b):
        agent_logger.warning(
            f"Iteração {iteration}: Interceptando submit_answer p/ forçar revisão (Advogado do Diabo)."
        )
        memory.scratchpad["_devil_advocate_triggered"] = True
        _da_result, _da_trace = build_devils_advocate_response(tc.id, iteration)
        tool_results_list.append(_da_result)
        yield _da_trace
        transition_reason = "devils_advocate_intervention"
        out["final_answer"] = final_answer
        out["final_citations"] = final_citations
        out["final_confidence"] = final_confidence
        out["submit_answer_found"] = False
        out["transition_reason"] = transition_reason
        return

    # --- Fase 1: Ground Truth + L3 Re-routing ---
    _l3_warnings = await run_ground_truth_validation(
        memory,
        t_args,
        iteration,
        temp_model_func,
    )
    if (
        _l3_warnings
        and iteration < effective_max_iterations - 1
        and not memory.scratchpad.get("_l3_rerouted", False)
    ):
        memory.scratchpad["_l3_rerouted"] = True
        _l3_result, _l3_trace = build_l3_reroute_response(tc.id, iteration, _l3_warnings)
        agent_logger.warning("[L3 Re-routing] Contradições detectadas. Reinjetando para correção.")
        tool_results_list.append(_l3_result)
        yield _l3_trace
        transition_reason = "l3_reroute_contradiction"
        # Returns immediately — doesn't make sense sanitizar/validar quotes
        # of an answer that has just been rejected by contradiction L3.
        out["final_answer"] = final_answer
        out["final_citations"] = final_citations
        out["final_confidence"] = final_confidence
        out["submit_answer_found"] = False
        out["transition_reason"] = transition_reason
        return

    # --- Fase 2: Sanitize + Validate ---
    final_answer = t_args.get("final_answer", t_args.get("answer", ""))
    valid_ids = collect_valid_ids(memory, messages)

    log_citation_event(
        "submit_answer_valid_id_snapshot",
        iteration=iteration,
        valid_ids=sorted(valid_ids),
        tracked_valid_ids=memory.scratchpad.get("valid_document_ids", []),
    )

    final_answer = sanitize_final_answer(final_answer, memory.source_registry)

    log_citation_event(
        "submit_answer_after_evidence_resolution",
        iteration=iteration,
        answer_preview=final_answer,
        inline_doc_ids=extract_inline_citation_tokens(final_answer),
    )

    expanded_citations, violations = validate_citations(
        final_answer,
        valid_ids,
        messages,
        memory,
        iteration,
    )

    # --- Fase 3: Violations branching ---
    if violations:
        if iteration < max_iterations - 1:
            # Active Rejection: retry with re-injected error message
            agent_logger.warning(
                f"Interceptado: LLM alucinou as citações: {violations}. Forçando re-tentativa."
            )
            log_citation_event(
                "submit_answer_rejected_invalid_ids",
                level="warning",
                iteration=iteration,
                violations=violations,
                answer_preview=final_answer,
            )
            error_msg = {
                "role": "tool",
                "tool_call_id": tc.id,
                "name": "submit_answer",
                "content": f"<ERRO> Citação Inexistente. Você usou [E...] com IDs que NÃO EXISTEM no contexto: {violations}. Liste APENAS IDs de `<document id='X'>` exibidos nas buscas. Corrija suas marcações.",
            }
            tool_results_list.append(error_msg)
            yield (
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"tool_exec_{tc.id}",
                            "type": "tool_finish",
                            "title": f"Submissão Rejeitada (IDs inválidos: {violations})",
                            "status": "error",
                            "output": "O Agente está corrigindo as fontes inventadas...",
                            "items": [],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            submit_answer_found = False
        else:
            # Active Abstention: strip tags + brand affected paragraphs
            agent_logger.warning(
                f"Abstenção Ativa: Citações alucinadas {violations} — marcando como não verificadas."
            )
            log_citation_event(
                "submit_answer_abstained_invalid_ids",
                level="warning",
                iteration=iteration,
                violations=violations,
                answer_preview=final_answer,
            )
            for v in violations:
                final_answer = re.sub(rf"\[\s*{re.escape(v)}[^\]]*\]", "", final_answer)
            from pathyderm.generation.citation_validator import apply_abstention

            final_answer, _, _ = apply_abstention(final_answer)
            submit_answer_found = True
    else:
        submit_answer_found = True

    # --- Fase 4: L4 Actor-Critic + Confidence Gate ---
    # Cost guard: jumps L4 for quick solved queries (≤2 iters)
    # with concrete quotes and high confidence. In this scenario the agent found
    # direct response — 2 extra LLM calls audit would be
    # disproportionate cost (latency + tokens) without practical gain.
    _has_inline_cites = bool(re.search(r"\[E\d+", final_answer))
    _skip_l4_trivial = (
        iteration <= 2
        and _has_inline_cites
        and t_args.get("confidence", t_args.get("confidence_score", 0.0)) >= 0.80
    )
    if _skip_l4_trivial:
        agent_logger.info(
            f"[L4 Skip] Query resolvida em {iteration} iter(s) com citações e "
            f"confidence >= 0.80 — pulando Actor-Critic (custo desproporcional)."
        )

    if submit_answer_found and not _skip_l4_trivial:
        _l4_result = await run_actor_critic(
            memory,
            global_config,
            iteration,
            effective_max_iterations,
            final_answer,
            original_query,
            temp_model_func,
            tc.id,
        )
        if _l4_result is not None:
            _l4_tool, _l4_trace, _should_block = _l4_result
            tool_results_list.append(_l4_tool)
            yield _l4_trace
            if _should_block:
                submit_answer_found = False
                transition_reason = "actor_critic_block"

        if submit_answer_found:
            _conf_result = check_confidence_gate(
                t_args,
                final_answer,
                memory,
                iteration,
                max_iterations,
                tc.id,
            )
            if _conf_result:
                tool_results_list.append(_conf_result)
                submit_answer_found = False

    # --- Fase 5: Aprovado — sync inline citations + yield final trace ---
    if submit_answer_found:
        final_citations, final_confidence = sync_inline_citations(
            final_answer,
            t_args,
            memory,
        )
        inline_ids = set(re.findall(r"\[(?:E)?([a-zA-Z0-9_-]+)", final_answer))
        declared_ids = {
            str(c.get("document_id", "")) for c in final_citations if c.get("document_id")
        }
        log_citation_event(
            "submit_answer_accepted",
            iteration=iteration,
            confidence=final_confidence,
            inline_ids=sorted(inline_ids),
            declared_ids=sorted(declared_ids),
            final_citations=final_citations,
            answer_preview=final_answer,
        )
        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": f"tool_exec_{tc.id}",
                        "type": "tool_finish",
                        "title": f"Resposta final encontrada (Confiança: {final_confidence})",
                        "status": "completed",
                        "items": [],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

    out["final_answer"] = final_answer
    out["final_citations"] = final_citations
    out["final_confidence"] = final_confidence
    out["submit_answer_found"] = submit_answer_found
    out["transition_reason"] = transition_reason

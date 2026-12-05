"""
[Slice 35] CiteFix Pipeline — Extracted from post_loop.py (Strangler Fig)

Complete validation and injection of citations in the final response,
executed after agent action loop. Three layers cascade:

    1. CiteFix v2 (validate_and_fix_citations)
       - Normalize grouped citations (expand [id_doc:A,B,C])
       - Inject [id_doc:X] in bare Table IDs when possible
       - Rodar validator principal (corrections + metrics)
       - Emit NDJSON citation_fix com diff
       - Avaliar recall e abstention_count

    2. RAGFlow Deterministic Injection (quando recall < 0.5)
       - Detect citation abuse (multiple citations → even id_doc)
       - Rodar insert_citations_by_similarity (token similarity, zero LLM)
       - If acceptable, dispense LLM fallback

    3. LLM Fallback (when RAGFlow didn't solve either)
       - Mount prompt with sources + answer without quotes
       - Chama ctx.client com timeout=20s
       - If successful, run validate_and_fix_citations again (post-inject)

O caller (post_loop.execute_post_loop) recebe via out-dict:
    out["final_answer"]: str (possibly rewritten)
    out["corrections"]: bool (True when some layer issued citation_fix)
"""

import asyncio
import json
import logging
import re
from collections.abc import AsyncGenerator
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


async def run_citefix_pipeline(
    ctx: Any,
    final_answer: str,
    real_context: list,
    memory: Any,
    corrections: bool,
    out: dict,
) -> AsyncGenerator[str, None]:
    """Executa CiteFix v2 + RAGFlow + LLM fallback. Yields NDJSON traces.

    Returns via `out`: {"final_answer": str, "corrections": bool}
    """
    try:
        from pathyderm.generation.citation_validator import (
            apply_abstention,  # noqa: F401  # Preservado para paridade com legado
            validate_and_fix_citations,
        )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": "citefix_start",
                        "type": "reasoning",
                        "title": "Validando integridade das fontes...",
                        "status": "in_progress",
                        "items": ["Auditando citações para garantir ausência de alucinações."],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

        # Normalize grouped citations
        def _expand_final_citations(text):
            def _exp(m):
                raw = m.group(1)
                if "|" in raw:
                    return m.group(0)
                parts = [p.strip() for p in raw.split(",") if p.strip()]
                if len(parts) > 1 and all(p.isdigit() for p in parts):
                    return " ".join(f"[id_doc:{p}]" for p in parts)
                return m.group(0)

            return re.sub(r"\[id_doc:([^\]]+)\]", _exp, text)

        final_answer = _expand_final_citations(final_answer)

        # Bare table ID → [id_doc:X]
        _known_ids = set(str(v) for v in memory.scratchpad.get("valid_document_ids", []))
        if _known_ids and "|" in final_answer:

            def _inject_table_citations(m):
                bare_id = m.group(1).strip()
                if bare_id in _known_ids:
                    return f"| {bare_id} [id_doc:{bare_id}] |"
                return m.group(0)

            final_answer = re.sub(r"\|\s*(\d{2,6})\s*\|", _inject_table_citations, final_answer)
            agent_logger.info(
                f"[TableCite] Post-processing de IDs bare em tabelas concluído "
                f"({len(_known_ids)} IDs conhecidos) ANTES da validação"
            )

        _citefix_t = ctx._ae_time.time()
        _sp_citefix = ctx._prof_start(
            "CiteFix Validation",
            "Pós-Processamento",
            "citefix",
            f"answer_len={len(final_answer)}, sources={len(real_context)}",
        )
        fixed_answer, cf_corrections, metrics = await validate_and_fix_citations(
            final_answer,
            real_context,
            embedding_func=getattr(ctx.rag_instance, "embedding_func", None),
        )
        if ctx.log_citation_event:
            ctx.log_citation_event(
                "citefix_result",
                corrections=cf_corrections,
                metrics=metrics,
                before_preview=final_answer,
                after_preview=fixed_answer,
                source_count=len(real_context),
            )
        ctx._prof_end(
            _sp_citefix,
            f"corrections={len(cf_corrections or [])}, recall={metrics.get('recall', 'N/A')}",
        )

        text_was_changed = final_answer != fixed_answer
        final_answer = fixed_answer

        if cf_corrections or text_was_changed:
            agent_logger.info(
                f"[⏱ CiteFix] {len(cf_corrections)} correções em {ctx._ae_time.time() - _citefix_t:.2f}s, recall={metrics.get('recall', 'N/A')}"
            )
        else:
            agent_logger.info(
                f"[⏱ CiteFix] 0 correções em {ctx._ae_time.time() - _citefix_t:.2f}s, recall={metrics.get('recall', 'N/A')}"
            )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": "citefix_start",
                        "type": "reasoning",
                        "title": "Citações validadas com sucesso"
                        if not cf_corrections
                        else f"Aplicadas {len(cf_corrections)} correções vitais",
                        "status": "completed",
                        "items": [],
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

        if cf_corrections or text_was_changed:
            corrections = True
            yield (
                json.dumps(
                    {
                        "type": "citation_fix",
                        "corrections": cf_corrections,
                        "text": final_answer,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )

        if metrics.get("abstention_count", 0) > 0:
            agent_logger.warning(
                f"CiteFix Abstention: {metrics.get('abstention_count')} parágrafos sem suporte de citação"
            )

        if metrics.get("recall", 1.0) < 0.5:
            agent_logger.warning(
                f"CiteFix: Low coverage — recall={metrics.get('recall')}, uncited={metrics.get('uncited_paragraphs')}"
            )
            yield (
                json.dumps(
                    {"type": "coverage_warning", "data": metrics},
                    ensure_ascii=False,
                )
                + "\n"
            )

            if real_context:
                try:
                    _cite_inject_t = ctx._ae_time.time()
                    _ragflow_skipped_llm = False
                    try:
                        from pathyderm.generation.citations.citation_injector import (
                            compute_citation_recall,
                            insert_citations_by_similarity,
                        )

                        _all_cited_ids = re.findall(r"\[id_doc:([^|\]]+)", final_answer)
                        _unique_cited = set(_all_cited_ids)
                        _monotonic_abuse = (
                            len(_all_cited_ids) >= 3
                            and len(_unique_cited) == 1
                            and memory.source_registry
                            and len(memory.source_registry) > 3
                        )
                        if _monotonic_abuse:
                            agent_logger.warning(
                                f"[Citation Abuse] Todas as {len(_all_cited_ids)} citações apontam "
                                f"para o mesmo id_doc:{_unique_cited.pop()}. "
                                f"Forçando re-injection com {len(memory.source_registry)} sources."
                            )
                            if ctx.log_citation_event:
                                ctx.log_citation_event(
                                    "citation_monotonic_abuse_detected",
                                    level="warning",
                                    cited_ids=_all_cited_ids,
                                    registry=ctx.summarize_registry(
                                        memory.source_registry, limit=25
                                    )
                                    if ctx.summarize_registry
                                    else [],
                                    answer_preview=final_answer,
                                )
                            final_answer = re.sub(r"\[id_doc:[^\]]+\]", "", final_answer).strip()
                            final_answer = re.sub(r"\s+([,.;:!?])", r"\1", final_answer)

                        _ragflow_recall = compute_citation_recall(
                            final_answer, memory.source_registry
                        )
                        if not memory.source_registry:
                            agent_logger.warning(
                                "[RAGFlow Injection] source_registry vazio. Não é possível injetar citações."
                            )
                            _ragflow_skipped_llm = False
                        elif _ragflow_recall < 0.5 or _monotonic_abuse:
                            yield (
                                json.dumps(
                                    {
                                        "type": "thinking",
                                        "step": {
                                            "id": "citation_injection",
                                            "type": "reasoning",
                                            "title": "Inserindo referências na resposta...",
                                            "status": "in_progress",
                                            "items": [
                                                "O agente esqueceu de citar as fontes. Corrigindo automaticamente..."
                                            ],
                                        },
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                            agent_logger.info(
                                f"[RAGFlow Injection] recall={_ragflow_recall:.2f}, "
                                f"tentando injection determinística com {len(memory.source_registry)} sources..."
                            )
                            _injected_answer, _inject_count = insert_citations_by_similarity(
                                final_answer, memory.source_registry
                            )
                            if _inject_count > 0:
                                final_answer = _injected_answer
                                agent_logger.info(
                                    f"[RAGFlow Injection] Sucesso: {_inject_count} citações "
                                    f"injetadas deterministicamente (zero custo LLM)."
                                )
                                _new_recall = compute_citation_recall(
                                    final_answer, memory.source_registry
                                )
                                agent_logger.info(
                                    f"[RAGFlow Injection] recall={_new_recall:.2f} — "
                                    f"dispensando fallback LLM (RAGFlow é suficiente)."
                                )
                                _ragflow_skipped_llm = True
                                corrections = True
                                yield (
                                    json.dumps(
                                        {
                                            "type": "citation_fix",
                                            "corrections": [
                                                {
                                                    "status": "ragflow_injected",
                                                    "count": _inject_count,
                                                    "reason": "Deterministic token-similarity injection (no LLM)",
                                                }
                                            ],
                                            "text": final_answer,
                                        },
                                        ensure_ascii=False,
                                    )
                                    + "\n"
                                )
                                yield (
                                    json.dumps(
                                        {
                                            "type": "thinking",
                                            "step": {
                                                "id": "citation_injection",
                                                "type": "reasoning",
                                                "title": f"Referências inseridas ({_inject_count} citações)",
                                                "status": "completed",
                                                "items": [
                                                    "Citações inseridas deterministicamente (RAGFlow)."
                                                ],
                                            },
                                        },
                                        ensure_ascii=False,
                                    )
                                    + "\n"
                                )
                        else:
                            agent_logger.info(
                                f"[RAGFlow Injection] sentence recall já é {_ragflow_recall:.2f} (>= 0.5). "
                                f"Dispensando fallback LLM."
                            )
                            _ragflow_skipped_llm = True
                            yield (
                                json.dumps(
                                    {
                                        "type": "citation_fix",
                                        "corrections": [
                                            {
                                                "status": "recall_sufficient",
                                                "reason": f"sentence recall={_ragflow_recall:.2f} >= 0.5",
                                            }
                                        ],
                                        "text": final_answer,
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                            corrections = True
                    except Exception as _ragflow_err:
                        agent_logger.debug(f"[RAGFlow Injection] Fallback failed: {_ragflow_err}")

                    if _ragflow_skipped_llm:
                        agent_logger.info("[RAGFlow Injection] Dispensou fallback LLM.")
                    else:
                        agent_logger.info(
                            "[⏱ CitationInjection] RAGFlow insuficiente, iniciando fallback LLM..."
                        )

                    # Small-model guard: LLM quote injection is expensive for models
                    # ≤2B (20s of timeout typically bursts — the model or responds
                    # in <3s or never). Better accept unquoted response
                    # than delay the final stream in 20s
                    # Fallback is still useful.
                    _est_params_b = float(
                        (ctx.global_config.get("advanced_config") or {}).get("_est_params_b")
                        or ctx.global_config.get("_est_params_b", 0)
                        or 0
                    )
                    if not _ragflow_skipped_llm and 0 < _est_params_b < 2:
                        agent_logger.info(
                            f"[CitationInjection] Skipping LLM fallback (modelo pequeno: "
                            f"~{_est_params_b}B, timeout de 20s seria desperdício)."
                        )
                        _ragflow_skipped_llm = True

                    if not _ragflow_skipped_llm:
                        sources_summary_parts = []
                        for rc in real_context[:10]:
                            did = str(rc.get("id", ""))
                            fname = rc.get("filename", rc.get("source", "?"))
                            page_raw = rc.get("page_number", rc.get("page", "1"))
                            if isinstance(page_raw, list) and page_raw:
                                page = str(page_raw[0])
                            else:
                                page = str(page_raw).strip("[]")
                            content_preview = str(rc.get("content", ""))[:400]
                            sources_summary_parts.append(
                                f'<source id="{did}" file="{fname}" page="{page}">\n{content_preview}\n</source>'
                            )
                        sources_block = "\n".join(sources_summary_parts)

                        citation_prompt = f"""Você recebeu uma resposta que foi gerada sem citações. Sua tarefa é REESCREVER essa resposta adicionando as marcações de citação [E...] nos locais corretos do texto.

REGRAS:
1. NÃO altere o conteúdo ou significado da resposta. Apenas ADICIONE as marcações.
2. Coloque a citação no formato [EX], onde X é o ID, etc. no final de cada frase ou parágrafo que corresponda a informações de uma fonte.
3. Se a tag <source> tem id="0", você escreve [E0]. Se tem id="12", você escreve [E12].
4. Se uma afirmação não corresponder a nenhuma fonte, deixe-a sem citação.
5. Retorne APENAS o texto reescrito com as citações, sem explicações.

## Resposta original (sem citações):
{final_answer}

## Fontes disponíveis:
{sources_block}

## Resposta reescrita (com citações [EX], onde X é o ID):"""

                        _sp_inject = ctx._prof_start(
                            "Citation Injection LLM",
                            "Pós-Processamento",
                            "citation_inject_llm",
                            f"answer_len={len(final_answer)}",
                        )
                        _sp_inject["system_prompt"] = "Auditor de citações (adicionar [E0])"[:200]
                        _sp_inject["user_prompt"] = citation_prompt[:500]

                        try:
                            inject_response = await asyncio.wait_for(
                                ctx.client.chat.completions.create(
                                    messages=[
                                        {
                                            "role": "system",
                                            "content": "Você é um auditor de citações. Sua única função é adicionar marcações [EX], onde X é o ID no texto recebido, baseando-se nas fontes fornecidas. Nunca altere o conteúdo.",
                                        },
                                        {
                                            "role": "user",
                                            "content": citation_prompt,
                                        },
                                    ],
                                    **ctx._build_completion_args(ctx.model_name),
                                ),
                                timeout=20.0,
                            )
                        except TimeoutError:
                            agent_logger.warning(
                                "[CitationInjection] LLM TIMEOUT após 20s — mantendo resposta como está."
                            )
                            inject_response = None

                        injected_text = (
                            inject_response.choices[0].message.content
                            if inject_response and inject_response.choices
                            else None
                        )
                        fallback_corrections = []
                        ctx._prof_end(_sp_inject, f"injected={'[E' in (injected_text or '')}")
                        _sp_inject["full_response"] = (injected_text or "")[:500]
                        if injected_text and "[E" in injected_text:
                            final_answer = injected_text.strip()
                            if ctx._resolve_evidence_ids:
                                final_answer = ctx._resolve_evidence_ids(
                                    final_answer, memory.source_registry
                                )
                            fallback_corrections = [{"status": "injected"}]
                            agent_logger.info(
                                f"[⏱ CitationInjection] Sucesso em {ctx._ae_time.time() - _cite_inject_t:.2f}s! Resposta reescrita com referências."
                            )
                            (
                                fixed_answer2,
                                corrections2,
                                metrics2,
                            ) = await validate_and_fix_citations(final_answer, real_context)
                            final_answer = fixed_answer2
                            if corrections2:
                                agent_logger.info(
                                    f"CiteFix (pós-inject): {len(corrections2)} correções adicionais."
                                )
                                fallback_corrections = corrections2
                        else:
                            agent_logger.warning(
                                "Fallback LLM não inseriu citações. Mantendo resposta sem footer mecânico."
                            )
                            fallback_corrections = [{"status": "inject_failed_no_footer"}]

                        yield (
                            json.dumps(
                                {
                                    "type": "citation_fix",
                                    "corrections": fallback_corrections,
                                    "text": final_answer,
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )
                        corrections = True

                        yield (
                            json.dumps(
                                {
                                    "type": "thinking",
                                    "step": {
                                        "id": "citation_injection",
                                        "type": "reasoning",
                                        "title": "Referências inseridas com sucesso",
                                        "status": "completed",
                                        "items": ["Citações adicionadas à resposta."],
                                    },
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )

                except Exception as inject_err:
                    agent_logger.warning(
                        f"Fallback LLM de citações falhou: {inject_err}. Mantendo resposta sem footer mecânico."
                    )

    except Exception as e:
        agent_logger.warning(f"Erro no CiteFix (Agent Mode): {e}")

    out["final_answer"] = final_answer
    out["corrections"] = corrections

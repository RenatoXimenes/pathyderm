"""
[Slice 35] CiteFix Pipeline — Extracted from post_loop.py (Strangler Fig)

Complete validation and injection of citations in the final answer,
executed after the agent action loop. Three layers in cascade:

    1. CiteFix v2 (validate_and_fix_citations)
       - Normalize grouped citations (expand [id_doc:A,B,C])
       - Inject [id_doc:X] in bare Table IDs when possible
       - Run the main validator (corrections + metrics)
       - Emit NDJSON citation_fix with diff
       - Evaluate recall and abstention_count

    2. RAGFlow Deterministic Injection (when recall < 0.5)
       - Detect citation abuse (multiple citations → same id_doc)
       - Run insert_citations_by_similarity (token similarity, zero LLM)
       - If acceptable, skip the LLM fallback

    3. LLM Fallback (when RAGFlow didn't solve it either)
       - Build a prompt with sources + the answer without citations
       - Call ctx.client with timeout=20s
       - If successful, run validate_and_fix_citations again (post-inject)

The caller (post_loop.execute_post_loop) receives via the out-dict:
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
    """Run CiteFix v2 + RAGFlow + LLM fallback. Yields NDJSON traces.

    Returns via `out`: {"final_answer": str, "corrections": bool}
    """
    try:
        from pathyderm.generation.citation_validator import (
            apply_abstention,  # noqa: F401  # Kept for parity with legacy
            validate_and_fix_citations,
        )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": "citefix_start",
                        "type": "reasoning",
                        "title": "Validating source integrity...",
                        "status": "in_progress",
                        "items": ["Auditing citations to ensure there are no hallucinations."],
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
                f"[TableCite] Post-processing of bare IDs in tables completed "
                f"({len(_known_ids)} known IDs) BEFORE validation"
            )

        _citefix_t = ctx._ae_time.time()
        _sp_citefix = ctx._prof_start(
            "CiteFix Validation",
            "Post-Processing",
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
                f"[⏱ CiteFix] {len(cf_corrections)} corrections in {ctx._ae_time.time() - _citefix_t:.2f}s, recall={metrics.get('recall', 'N/A')}"
            )
        else:
            agent_logger.info(
                f"[⏱ CiteFix] 0 corrections in {ctx._ae_time.time() - _citefix_t:.2f}s, recall={metrics.get('recall', 'N/A')}"
            )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": "citefix_start",
                        "type": "reasoning",
                        "title": "Citations validated successfully"
                        if not cf_corrections
                        else f"Applied {len(cf_corrections)} vital corrections",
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
                f"CiteFix Abstention: {metrics.get('abstention_count')} paragraphs without citation support"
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
                                f"[Citation Abuse] All {len(_all_cited_ids)} citations point "
                                f"to the same id_doc:{_unique_cited.pop()}. "
                                f"Forcing re-injection with {len(memory.source_registry)} sources."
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
                                "[RAGFlow Injection] source_registry empty. Cannot inject citations."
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
                                            "title": "Inserting references into the answer...",
                                            "status": "in_progress",
                                            "items": [
                                                "The agent forgot to cite the sources. Correcting automatically..."
                                            ],
                                        },
                                    },
                                    ensure_ascii=False,
                                )
                                + "\n"
                            )
                            agent_logger.info(
                                f"[RAGFlow Injection] recall={_ragflow_recall:.2f}, "
                                f"attempting deterministic injection with {len(memory.source_registry)} sources..."
                            )
                            _injected_answer, _inject_count = insert_citations_by_similarity(
                                final_answer, memory.source_registry
                            )
                            if _inject_count > 0:
                                final_answer = _injected_answer
                                agent_logger.info(
                                    f"[RAGFlow Injection] Success: {_inject_count} citations "
                                    f"injected deterministically (zero LLM cost)."
                                )
                                _new_recall = compute_citation_recall(
                                    final_answer, memory.source_registry
                                )
                                agent_logger.info(
                                    f"[RAGFlow Injection] recall={_new_recall:.2f} — "
                                    f"skipping LLM fallback (RAGFlow is sufficient)."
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
                                                "title": f"References inserted ({_inject_count} citations)",
                                                "status": "completed",
                                                "items": [
                                                    "Citations inserted deterministically (RAGFlow)."
                                                ],
                                            },
                                        },
                                        ensure_ascii=False,
                                    )
                                    + "\n"
                                )
                        else:
                            agent_logger.info(
                                f"[RAGFlow Injection] sentence recall is already {_ragflow_recall:.2f} (>= 0.5). "
                                f"Skipping LLM fallback."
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
                        agent_logger.info("[RAGFlow Injection] Skipped LLM fallback.")
                    else:
                        agent_logger.info(
                            "[⏱ CitationInjection] RAGFlow insufficient, starting LLM fallback..."
                        )

                    # Small-model guard: LLM citation injection is expensive for models
                    # ≤2B (the 20s timeout is typically blown — the model either responds
                    # in <3s or never). Better to accept an uncited answer
                    # than delay the final stream by 20s.
                    # For larger models the fallback is still useful.
                    _est_params_b = float(
                        (ctx.global_config.get("advanced_config") or {}).get("_est_params_b")
                        or ctx.global_config.get("_est_params_b", 0)
                        or 0
                    )
                    if not _ragflow_skipped_llm and 0 < _est_params_b < 2:
                        agent_logger.info(
                            f"[CitationInjection] Skipping LLM fallback (small model: "
                            f"~{_est_params_b}B, a 20s timeout would be wasted)."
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

                        citation_prompt = f"""You received an answer that was generated without citations. Your task is to REWRITE this answer adding the citation markers [E...] in the correct places in the text.

RULES:
1. DO NOT change the content or meaning of the answer. Only ADD the markers.
2. Place the citation in the format [EX], where X is the ID, etc. at the end of each sentence or paragraph that corresponds to information from a source.
3. If the <source> tag has id="0", you write [E0]. If it has id="12", you write [E12].
4. If a statement does not correspond to any source, leave it without a citation.
5. Return ONLY the rewritten text with the citations, without explanations.

## Original answer (without citations):
{final_answer}

## Available sources:
{sources_block}

## Rewritten answer (with citations [EX], where X is the ID):"""

                        _sp_inject = ctx._prof_start(
                            "Citation Injection LLM",
                            "Post-Processing",
                            "citation_inject_llm",
                            f"answer_len={len(final_answer)}",
                        )
                        _sp_inject["system_prompt"] = "Citation auditor (add [E0])"[:200]
                        _sp_inject["user_prompt"] = citation_prompt[:500]

                        try:
                            inject_response = await asyncio.wait_for(
                                ctx.client.chat.completions.create(
                                    messages=[
                                        {
                                            "role": "system",
                                            "content": "You are a citation auditor. Your only job is to add [EX] markers, where X is the ID, to the received text, based on the provided sources. Never change the content.",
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
                                "[CitationInjection] LLM TIMEOUT after 20s — keeping the answer as is."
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
                                f"[⏱ CitationInjection] Success in {ctx._ae_time.time() - _cite_inject_t:.2f}s! Answer rewritten with references."
                            )
                            (
                                fixed_answer2,
                                corrections2,
                                metrics2,
                            ) = await validate_and_fix_citations(final_answer, real_context)
                            final_answer = fixed_answer2
                            if corrections2:
                                agent_logger.info(
                                    f"CiteFix (post-inject): {len(corrections2)} additional corrections."
                                )
                                fallback_corrections = corrections2
                        else:
                            agent_logger.warning(
                                "LLM fallback did not insert citations. Keeping answer without mechanical footer."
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
                                        "title": "References inserted successfully",
                                        "status": "completed",
                                        "items": ["Citations added to the answer."],
                                    },
                                },
                                ensure_ascii=False,
                            )
                            + "\n"
                        )

                except Exception as inject_err:
                    agent_logger.warning(
                        f"Citation LLM fallback failed: {inject_err}. Keeping answer without mechanical footer."
                    )

    except Exception as e:
        agent_logger.warning(f"CiteFix error (Agent Mode): {e}")

    out["final_answer"] = final_answer
    out["corrections"] = corrections

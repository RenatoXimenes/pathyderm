"""
VCD Pipeline — VeritasGate: Verified Claim Decoding

Proof-Gated Generation over Claim-Bound Evidence.

The pipeline runs in 5 steps:
  Phase 1: Adversarial Claim Planning → LLM decomposes want into verifiable plans
  Phase 2: Evidence Retrieval          → Directed search per claim (support + falsification)
  Phase 3: Sufficiency Verification    → LLM-as-Judge scores each claim
  Phase 4: Repair Search (optional)    → One retry for required but insufficient claims
  Phase 5: Proof-Gated Generation      → Final LLM renders answer constrained by proof

All phases emit NDJSON `thinking` events compatible with the Agent Trace UI.
"""

import asyncio
import json
import re
import time
from collections.abc import AsyncIterator

from pathyderm.lib.base import (
    BaseGraphStorage,
    BaseKVStorage,
    BaseVectorStorage,
    QueryParam,
    TextChunkSchema,
)
from pathyderm.lib.utils import logger

from .prompts import (
    CLAIM_EXTRACTION_PROMPT,
    CLAIM_VERIFICATION_PROMPT,
    PROOF_GATED_GENERATION_PROMPT,
    SINGLE_CLAIM_VERIFICATION_PROMPT,
)


def _as_event(payload: dict) -> str:
    return json.dumps(payload, ensure_ascii=False) + "\n"


def _vcd_thinking(step_id: str, title: str, status: str, items: list | None = None, **extra) -> str:
    step = {
        "id": f"vcd_{step_id}",
        "type": "reasoning",
        "title": title,
        "status": status,
        "items": items or [],
        **extra,
    }
    return _as_event({"type": "thinking", "step": step})


def _extract_json_from_response(text: str) -> dict | None:
    if not text:
        return None
    text = text.strip()
    # Remove <think>...</think> blocks from reasoning models
    text = re.sub(r"<think>[\s\S]*?</think>", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if match:
        try:
            return json.loads(match.group(1).strip())
        except json.JSONDecodeError:
            pass
    brace_start = text.find("{")
    brace_end = text.rfind("}")
    if brace_start != -1 and brace_end > brace_start:
        try:
            return json.loads(text[brace_start : brace_end + 1])
        except json.JSONDecodeError:
            pass
    return None


async def _call_llm(use_model_func, prompt: str, system_prompt: str) -> str:
    """Call LLM with fallback for different function signatures."""
    try:
        return await use_model_func(prompt, system_prompt=system_prompt, stream=False)
    except TypeError:
        # Some model funcs don't accept stream=False
        return await use_model_func(prompt, system_prompt=system_prompt)


async def _search_chunks(chunks_vdb, query: str, top_k: int = 5, document_ids=None) -> list:
    """Search chunks_vdb with error handling."""
    if chunks_vdb is None:
        return []
    try:
        results = await chunks_vdb.query(query, top_k=top_k, document_ids=document_ids)
        return results or []
    except Exception as e:
        logger.warning(f"[VCD] Chunk search failed for '{query[:40]}': {e}")
        return []


async def _search_for_claim(
    chunks_vdb, claim_id: str, query: str, query_kind: str, top_k: int = 5, document_ids=None
) -> list:
    """Search chunks_vdb and tag results with claim info."""
    results = await _search_chunks(chunks_vdb, query, top_k, document_ids)
    for r in results:
        r["_vcd_claim_id"] = claim_id
        r["_vcd_query"] = query
        r["_vcd_query_kind"] = query_kind
    return results


def _build_evidence_text(context_data: list, max_items: int = 20) -> str:
    """Build formatted evidence text from context_data list."""
    parts = []
    for idx, cd in enumerate(context_data[:max_items]):
        content = cd.get("content", "")
        filename = (
            cd.get("source_filename")
            or cd.get("filename")
            or cd.get("meta", {}).get("filename", "?")
        )
        doc_id = cd.get("id") or cd.get("chunk_id") or str(idx + 1)
        page = cd.get("page_number") or cd.get("meta", {}).get("page_number", "")
        page_str = f" p.{page}" if page else ""

        hits = cd.get("_vcd_hits", [])
        meta_str = ""
        if hits:
            hit_str = "; ".join(
                f'claim:{h.get("claim_id")} | kind:{h.get("query_kind")} | query:"{h.get("query")}"'
                for h in hits
                if h.get("claim_id")
            )
            if hit_str:
                meta_str = f" [{hit_str}]"

        parts.append(f"[id_doc:{doc_id}]{meta_str} (arquivo: {filename}{page_str})\n{content}\n")
    return "\n---\n".join(parts)


def _build_source_items(context_data: list, max_items: int = 30) -> list:
    """Build source items for the citation sidebar."""
    items = []
    for idx, cd in enumerate(context_data[:max_items]):
        items.append(
            {
                "id": cd.get("id") or cd.get("chunk_id") or str(idx + 1),
                "content": (cd.get("content") or "")[:500],
                "source_filename": (
                    cd.get("source_filename")
                    or cd.get("filename")
                    or cd.get("meta", {}).get("filename", "")
                ),
                "page_number": cd.get("page_number") or cd.get("meta", {}).get("page_number"),
                "document_id": (
                    cd.get("document_id")
                    or cd.get("parent_doc_id")
                    or cd.get("meta", {}).get("document_id")
                ),
                "start_line": cd.get("start_line") or cd.get("meta", {}).get("start_line"),
                "end_line": cd.get("end_line") or cd.get("meta", {}).get("end_line"),
            }
        )
    return items


# ═══════════════════════════════════════════════════════════════════════
# Parallel Claim Workers (fan-out architecture, up to 6 concurrent)
# ═══════════════════════════════════════════════════════════════════════

MAX_PARALLEL_WORKERS = 6


async def _verify_single_claim(
    use_model_func,
    query: str,
    claim: dict,
    evidence_text: str,
) -> dict:
    """Verify a single claim against evidence. Returns verified_claim dict."""
    prompt = SINGLE_CLAIM_VERIFICATION_PROMPT.format(
        query=query,
        claim_id=claim.get("id", "?"),
        claim_description=claim.get("description", ""),
        expected_evidence_type=claim.get("expected_evidence_type", "other"),
        evidence_text=evidence_text[:12000],
    )
    try:
        response = await _call_llm(
            use_model_func,
            prompt,
            "Você é um verificador de suficiência documental. Seja rigoroso. Responda apenas em JSON.",
        )
    except Exception as e:
        logger.error(f"[VCD-Worker] Verification failed for {claim.get('id')}: {e}")
        return _fallback_single_claim(claim)

    data = _extract_json_from_response(response)
    if not data or "claim_id" not in data:
        logger.warning(f"[VCD-Worker] Invalid JSON for {claim.get('id')}: {response[:300]}")
        return _fallback_single_claim(claim)

    return _normalize_single_claim(data, claim)


def _fallback_single_claim(claim: dict) -> dict:
    return {
        "claim_id": claim["id"],
        "status": "insufficient",
        "supporting_evidence": [],
        "contradicting_evidence": [],
        "exception_evidence": [],
        "missing_conditions": ["Verificação automática falhou"],
        "repair_queries": [],
        "confidence": 0.0,
        "verifier_summary": "Verificação falhou — tratando como insuficiente.",
    }


def _normalize_single_claim(vc: dict, claim: dict) -> dict:
    VALID = {"supported", "contradicted", "insufficient", "conditionally_supported"}
    if vc.get("status") not in VALID:
        vc["status"] = "insufficient"
    if vc["status"] == "supported" and not vc.get("supporting_evidence"):
        vc["status"] = "insufficient"
        vc.setdefault("missing_conditions", []).append("Sem supporting_evidence direta")
    vc["claim_id"] = claim["id"]
    return vc


async def _process_claim_worker(
    claim: dict,
    query: str,
    chunks_vdb,
    document_ids,
    use_model_func,
    primary_evidence: list,
    semaphore: asyncio.Semaphore,
) -> dict:
    """
    Worker: retrieve evidence + verify + repair for ONE claim.
    Returns {claim_id, verified_claim, context_data, timings}.
    """
    async with semaphore:
        t0 = time.time()
        cid = claim.get("id", "?")
        worker_context = []

        # ── Retrieve: search_queries + falsification_queries + missing ──
        search_tasks = []
        seen = set()
        for sq in claim.get("search_queries", []):
            if sq not in seen and len(search_tasks) < 4:
                seen.add(sq)
                search_tasks.append(
                    _search_for_claim(chunks_vdb, cid, sq, "support", 5, document_ids)
                )
        for fq in claim.get("falsification_queries", []):
            if fq not in seen and len(search_tasks) < 6:
                seen.add(fq)
                search_tasks.append(
                    _search_for_claim(chunks_vdb, cid, fq, "falsification", 5, document_ids)
                )
        for mq in claim.get("missing_evidence_queries", []):
            if mq not in seen and len(search_tasks) < 8:
                seen.add(mq)
                search_tasks.append(
                    _search_for_claim(chunks_vdb, cid, mq, "missing_evidence", 5, document_ids)
                )

        if search_tasks:
            results = await asyncio.gather(*search_tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, list):
                    worker_context.extend(r)

        retrieve_time = round(time.time() - t0, 2)

        # ── Combine with primary evidence for verification ──
        combined_for_verify = list(primary_evidence) + worker_context
        evidence_text = _build_evidence_text(combined_for_verify, max_items=15)

        # ── Verify ──
        t1 = time.time()
        verified = await _verify_single_claim(use_model_func, query, claim, evidence_text)
        verify_time = round(time.time() - t1, 2)

        # ── Repair (one shot) if insufficient and required ──
        repair_time = 0.0
        if verified.get("status") in ("insufficient", "conditionally_supported") and claim.get(
            "required_to_answer", True
        ):
            t2 = time.time()
            repair_queries = set(verified.get("repair_queries", []))
            for mc in verified.get("missing_conditions", []):
                repair_queries.add(mc)
            new_queries = [q for q in repair_queries if q not in seen][:4]

            if new_queries:
                repair_tasks = [
                    _search_for_claim(chunks_vdb, cid, q, "repair", 5, document_ids)
                    for q in new_queries
                ]
                repair_results = await asyncio.gather(*repair_tasks, return_exceptions=True)
                for r in repair_results:
                    if isinstance(r, list):
                        worker_context.extend(r)

                # Re-verify with expanded evidence
                combined_for_verify = list(primary_evidence) + worker_context
                evidence_text = _build_evidence_text(combined_for_verify, max_items=15)
                verified = await _verify_single_claim(use_model_func, query, claim, evidence_text)

            repair_time = round(time.time() - t2, 2)

        total_time = round(time.time() - t0, 2)
        logger.info(
            f"[VCD-Worker] {cid}: status={verified.get('status')} "
            f"retrieve={retrieve_time}s verify={verify_time}s repair={repair_time}s total={total_time}s"
        )

        return {
            "claim_id": cid,
            "verified_claim": verified,
            "context_data": worker_context,
            "timings": {
                "retrieve": retrieve_time,
                "verify": verify_time,
                "repair": repair_time,
                "total": total_time,
            },
        }


async def _fan_out_claims(
    claims: list,
    query: str,
    chunks_vdb,
    document_ids,
    use_model_func,
    primary_evidence: list,
) -> tuple[list[dict], list[dict], dict]:
    """
    Orchestrate up to MAX_PARALLEL_WORKERS concurrent claim workers.
    Returns (verified_claims, all_context_data, worker_timings).
    """
    max_workers = min(len(claims), MAX_PARALLEL_WORKERS)
    semaphore = asyncio.Semaphore(max_workers)

    tasks = [
        _process_claim_worker(
            claim,
            query,
            chunks_vdb,
            document_ids,
            use_model_func,
            primary_evidence,
            semaphore,
        )
        for claim in claims
    ]

    results = await asyncio.gather(*tasks, return_exceptions=True)

    verified_claims = []
    all_worker_context = []
    worker_timings = {}

    for i, r in enumerate(results):
        if isinstance(r, Exception):
            logger.error(f"[VCD-FanOut] Worker {i} failed: {r}")
            verified_claims.append(_fallback_single_claim(claims[i]))
            continue
        verified_claims.append(r["verified_claim"])
        all_worker_context.extend(r["context_data"])
        worker_timings[r["claim_id"]] = r["timings"]

    return verified_claims, all_worker_context, worker_timings


async def vcd_query_stream(
    query: str,
    knowledge_graph_inst: BaseGraphStorage,
    entities_vdb: BaseVectorStorage,
    relationships_vdb: BaseVectorStorage,
    text_chunks_db: BaseKVStorage[TextChunkSchema],
    query_param: QueryParam,
    global_config: dict,
    hashing_kv: BaseKVStorage | None = None,
    full_docs_db: BaseKVStorage | None = None,
    chunks_vdb: BaseVectorStorage | None = None,
) -> AsyncIterator[str]:
    """
    VeritasGate VCD Pipeline — Proof-Gated Generation.

    Yields NDJSON events: thinking, context, meta, token, error
    """
    total_start = time.time()
    use_model_func = global_config["llm_model_func"]
    llm_kwargs = global_config.get("llm_model_kwargs", {}) or {}

    # ═══════════════════════════════════════════════════════════════════
    # PHASE 1: Adversarial Claim Planning
    # ═══════════════════════════════════════════════════════════════════
    yield _vcd_thinking(
        "phase1",
        "⏳ Decompondo pergunta em claims verificáveis...",
        "in_progress",
        items=[
            "Analisando quais alegações precisam ser provadas, refutadas ou tratadas como ausentes"
        ],
    )

    phase1_start = time.time()
    claim_prompt = CLAIM_EXTRACTION_PROMPT.format(query=query)

    try:
        claim_response = await _call_llm(
            use_model_func,
            claim_prompt,
            "Você é um planejador adversarial de prova documental. Responda apenas em JSON.",
        )
    except Exception as e:
        logger.error(f"[VCD] Phase 1 failed: {e}")
        yield _vcd_thinking(
            "phase1", "⏳ Decomposição de claims", "error", items=[f"Erro: {str(e)[:200]}"]
        )
        yield _as_event({"type": "error", "content": f"VCD Phase 1 failed: {e}"})
        return

    claims_data = _extract_json_from_response(claim_response)
    if not claims_data or "claims" not in claims_data:
        logger.warning(f"[VCD] Phase 1 invalid JSON. Raw: {claim_response[:500]}")
        claims_data = {
            "claims": [
                {
                    "id": "C1",
                    "description": query,
                    "required_to_answer": True,
                    "expected_evidence_type": "other",
                    "search_queries": [query],
                    "falsification_queries": [],
                }
            ]
        }

    claims = claims_data["claims"]
    phase1_time = round(time.time() - phase1_start, 2)

    claim_items = []
    for c in claims:
        req = "🔴 obrigatória" if c.get("required_to_answer", True) else "🟡 auxiliar"
        etype = c.get("expected_evidence_type", "other")
        claim_items.append(f"{c['id']} [{etype}] ({req}): {c['description'][:90]}")

    yield _vcd_thinking(
        "phase1",
        "⏳ Decompondo pergunta em claims verificáveis...",
        "completed",
        items=[f"{len(claims)} claim(s) identificada(s) em {phase1_time}s"] + claim_items,
        metadata={"duration_s": phase1_time, "claim_count": len(claims)},
    )

    # ═══════════════════════════════════════════════════════════════════
    # PHASE 2: Primary Evidence Retrieval (shared context base)
    # ═══════════════════════════════════════════════════════════════════
    yield _vcd_thinking(
        "phase2",
        "🔍 Recuperando evidências primárias do grafo...",
        "in_progress",
        items=[f"Buscando contexto base para {len(claims)} claims"],
    )

    phase2_start = time.time()
    all_context_data = []
    context_by_cid = {}

    def _add_chunks(chunks: list):
        for cd in chunks:
            cid = cd.get("chunk_id") or cd.get("id") or cd.get("source_chunk_id")
            if not cid:
                all_context_data.append(cd)
                continue
            cid = str(cid)
            hit = {
                "claim_id": cd.get("_vcd_claim_id"),
                "query": cd.get("_vcd_query"),
                "query_kind": cd.get("_vcd_query_kind"),
            }
            existing = context_by_cid.get(cid)
            if existing:
                existing.setdefault("_vcd_hits", []).append(hit)
                continue
            cd["_vcd_hits"] = [hit]
            context_by_cid[cid] = cd
            all_context_data.append(cd)

    # Primary retrieval via existing context_builder
    from pathyderm.retrieval.context_builder import _build_query_context

    try:
        context, context_data_raw, _ = await _build_query_context(
            ["", ""],
            knowledge_graph_inst,
            entities_vdb,
            relationships_vdb,
            text_chunks_db,
            query_param,
            full_docs_db,
            chunks_vdb,
            original_query=query,
            global_config=global_config,
        )
        if context_data_raw:
            for cd in context_data_raw:
                cd["_vcd_claim_id"] = None
                cd["_vcd_query"] = query
                cd["_vcd_query_kind"] = "primary"
            _add_chunks(context_data_raw)
    except Exception as e:
        logger.warning(f"[VCD] Primary retrieval failed: {e}")

    phase2_time = round(time.time() - phase2_start, 2)

    yield _vcd_thinking(
        "phase2",
        "🔍 Recuperando evidências primárias do grafo...",
        "completed",
        items=[f"{len(all_context_data)} evidências primárias em {phase2_time}s"],
        metadata={"duration_s": phase2_time, "evidence_count": len(all_context_data)},
    )

    # ═══════════════════════════════════════════════════════════════════
    # PHASES 2b+3+4: Parallel Fan-Out — retrieve+verify+repair per claim
    # ═══════════════════════════════════════════════════════════════════
    n_workers = min(len(claims), MAX_PARALLEL_WORKERS)
    yield _vcd_thinking(
        "phase3_parallel",
        f"⚡ Verificando {len(claims)} claims em paralelo ({n_workers} workers)...",
        "in_progress",
        items=[
            f"{len(claims)} claim(s) → busca dirigida + verificação + reparo",
            f"Até {n_workers} workers concorrentes",
        ],
    )

    fanout_start = time.time()

    verified_claims, worker_context, worker_timings = await _fan_out_claims(
        claims=claims,
        query=query,
        chunks_vdb=chunks_vdb,
        document_ids=query_param.document_ids,
        use_model_func=use_model_func,
        primary_evidence=all_context_data,
    )

    # Merge worker context into all_context_data (dedup by chunk_id)
    _add_chunks(worker_context)

    fanout_time = round(time.time() - fanout_start, 2)

    # Emit updated context for citation sidebar
    yield _as_event({"type": "context", "data": _build_source_items(all_context_data)})

    status_counts = _count_statuses(verified_claims)
    verification_items = _format_verification_items(verified_claims, claims)

    # Build worker timing summary
    worker_summary = []
    for cid, t in worker_timings.items():
        worker_summary.append(
            f"  {cid}: retrieve={t['retrieve']}s verify={t['verify']}s "
            f"repair={t['repair']}s total={t['total']}s"
        )

    yield _vcd_thinking(
        "phase3_parallel",
        f"⚡ Verificando {len(claims)} claims em paralelo ({n_workers} workers)...",
        "completed",
        items=[
            f"Fan-out concluído em {fanout_time}s (vs ~{fanout_time * len(claims):.0f}s sequencial)",
            f"✅ Suportadas: {status_counts['supported']} | "
            f"🔶 Condicionais: {status_counts['conditionally_supported']} | "
            f"⚠️ Insuficientes: {status_counts['insufficient']} | "
            f"❌ Contraditas: {status_counts['contradicted']}",
            f"{len(all_context_data)} evidências totais recuperadas",
        ]
        + verification_items
        + worker_summary,
        metadata={
            "duration_s": fanout_time,
            "status_counts": status_counts,
            "worker_timings": worker_timings,
        },
    )

    repair_time = 0.0  # Repair is now embedded in each worker

    # ═══════════════════════════════════════════════════════════════════
    # PHASE 5: Proof-Gated Generation (Constrained Rendering)
    # ═══════════════════════════════════════════════════════════════════
    yield _vcd_thinking(
        "phase5",
        "🧾 Montando certificado de prova e gerando resposta...",
        "in_progress",
        items=["Gerando resposta bloqueada por prova — apenas claims verificadas serão afirmadas"],
    )

    phase5_start = time.time()

    # Build enriched proof certificate: join claim metadata into verified_claims
    # so the renderer knows which claims are required_to_answer
    enriched_verified = []
    for vc in verified_claims:
        cid = vc.get("claim_id", "")
        claim_obj = next((c for c in claims if c["id"] == cid), {})
        enriched_vc = {
            **vc,
            "description": claim_obj.get("description", ""),
            "required_to_answer": claim_obj.get("required_to_answer", True),
            "expected_evidence_type": claim_obj.get("expected_evidence_type", "other"),
        }
        enriched_verified.append(enriched_vc)
    enriched_certificate = {"verified_claims": enriched_verified}

    proof_certificate = json.dumps(enriched_certificate, ensure_ascii=False, indent=2)
    context_for_llm = _build_evidence_text(all_context_data, max_items=15)

    generation_prompt = PROOF_GATED_GENERATION_PROMPT.format(
        query=query,
        proof_certificate=proof_certificate,
        context_data=context_for_llm,
    )

    # Resolve streaming function
    from pathyderm.streaming.stream import _resolve_stream_func

    stream_func = _resolve_stream_func(global_config, use_model_func, llm_kwargs)

    safe_kwargs = dict(llm_kwargs)
    for drop_key in (
        "model",
        "provider",
        "agent_mode",
        "vcd_mode",
        "folder_id",
        "thread_uuid",
        "namespace",
    ):
        safe_kwargs.pop(drop_key, None)
    safe_kwargs["model"] = global_config.get("llm_model_name", "")
    if "max_tokens" not in safe_kwargs and "max_completion_tokens" not in safe_kwargs:
        safe_kwargs["max_tokens"] = 4096

    try:
        if stream_func is None:
            response = await _call_llm(use_model_func, query, generation_prompt)
            yield _as_event({"type": "token", "content": response})
        else:
            _in_reasoning = False
            _reasoning_emitted = False
            _has_content = False

            system_prompt_static = "Você é um gerador de respostas verificadas. Obedeça estritamente ao certificado e use APENAS as informações aprovadas para responder."
            async for token in stream_func(
                generation_prompt,
                system_prompt=system_prompt_static,
                history_messages=query_param.history_messages or [],
                **safe_kwargs,
            ):
                if token.strip() == "<think>" or token.strip().startswith("<think>"):
                    _in_reasoning = True
                    if not _reasoning_emitted:
                        yield _vcd_thinking(
                            "phase5_reasoning",
                            "🧾 Aplicando regras do certificado...",
                            "in_progress",
                        )
                        _reasoning_emitted = True
                    continue

                if _in_reasoning:
                    if "</think>" in token:
                        _in_reasoning = False
                        yield _vcd_thinking(
                            "phase5_reasoning",
                            "✍️ Redigindo resposta verificada...",
                            "completed",
                        )
                        after = token.split("</think>", 1)[1]
                        if after and after.strip():
                            _has_content = True
                            yield _as_event({"type": "token", "content": after})
                    continue

                _has_content = True
                yield _as_event({"type": "token", "content": token})

    except Exception as e:
        logger.error(f"[VCD] Phase 5 generation failed: {e}", exc_info=True)
        yield _as_event({"type": "error", "content": f"VCD generation failed: {e}"})
        return

    phase5_time = round(time.time() - phase5_start, 2)
    total_time = round(time.time() - total_start, 2)

    yield _vcd_thinking(
        "phase5",
        "🧾 Montando certificado de prova e gerando resposta...",
        "completed",
        items=[f"Resposta gerada em {phase5_time}s (total ProofRAG: {total_time}s)"],
        metadata={"duration_s": phase5_time},
    )

    yield _as_event(
        {
            "type": "meta",
            "data": {
                "mode": "vcd_proofrag",
                "proof_certificate": enriched_certificate,
                "raw_verification": {"verified_claims": verified_claims},
                "claims": claims_data,
                "required_claims_metrics": {
                    "total": len([c for c in claims if c.get("required_to_answer", True)]),
                    "supported": len(
                        [
                            vc
                            for vc in enriched_verified
                            if vc.get("required_to_answer", True)
                            and vc.get("status") == "supported"
                        ]
                    ),
                    "insufficient": len(
                        [
                            vc
                            for vc in enriched_verified
                            if vc.get("required_to_answer", True)
                            and vc.get("status") == "insufficient"
                        ]
                    ),
                    "contradicted": len(
                        [
                            vc
                            for vc in enriched_verified
                            if vc.get("required_to_answer", True)
                            and vc.get("status") == "contradicted"
                        ]
                    ),
                },
                "step_timings": {
                    "phase1_claim_planning": phase1_time,
                    "phase2_primary_retrieval": phase2_time,
                    "phase2b_3_4_parallel_fanout": fanout_time,
                    "phase5_proof_gated_generation": phase5_time,
                    "total": total_time,
                    "worker_timings": worker_timings,
                },
                "status_counts": status_counts,
                "evidence_count": len(all_context_data),
                "user_query": query,
            },
        }
    )


# ── Helpers ──────────────────────────────────────────────────────────


async def _run_verification(
    use_model_func, query: str, claims_json: str, evidence_text: str, claims: list
) -> dict:
    """Run the sufficiency verification LLM call."""
    verification_prompt = CLAIM_VERIFICATION_PROMPT.format(
        query=query,
        claims_json=claims_json,
        evidence_text=evidence_text[:15000],
    )
    try:
        response = await _call_llm(
            use_model_func,
            verification_prompt,
            "Você é um verificador de suficiência documental. Seja rigoroso. Responda apenas em JSON.",
        )
    except Exception as e:
        logger.error(f"[VCD] Verification failed: {e}")
        return _fallback_verification(claims)

    data = _extract_json_from_response(response)
    if not data or "verified_claims" not in data:
        logger.warning(f"[VCD] Verification invalid JSON. Raw: {response[:500]}")
        return _fallback_verification(claims)

    return _normalize_verification(data, claims)


def _normalize_verification(data: dict, claims: list) -> dict:
    VALID_STATUSES = {"supported", "contradicted", "insufficient", "conditionally_supported"}
    by_id = {vc.get("claim_id"): vc for vc in data.get("verified_claims", [])}
    normalized = []
    for c in claims:
        vc = by_id.get(c["id"])
        if not vc:
            normalized.append(
                {
                    "claim_id": c["id"],
                    "status": "insufficient",
                    "supporting_evidence": [],
                    "contradicting_evidence": [],
                    "exception_evidence": [],
                    "missing_conditions": ["Claim não foi verificada pelo modelo"],
                    "confidence": 0.0,
                    "verifier_summary": "Ausente na resposta do verificador.",
                }
            )
            continue
        if vc.get("status") not in VALID_STATUSES:
            vc["status"] = "insufficient"
        if vc["status"] == "supported" and not vc.get("supporting_evidence"):
            vc["status"] = "insufficient"
            vc.setdefault("missing_conditions", []).append("Sem supporting_evidence direta")
        normalized.append(vc)
    return {"verified_claims": normalized}


def _fallback_verification(claims: list) -> dict:
    return {
        "verified_claims": [
            {
                "claim_id": c["id"],
                "status": "insufficient",
                "supporting_evidence": [],
                "contradicting_evidence": [],
                "exception_evidence": [],
                "missing_conditions": ["Verificação automática falhou"],
                "confidence": 0.0,
                "verifier_summary": "Verificação falhou — tratando como insuficiente.",
            }
            for c in claims
        ]
    }


def _count_statuses(verified_claims: list) -> dict:
    counts = {"supported": 0, "contradicted": 0, "insufficient": 0, "conditionally_supported": 0}
    for vc in verified_claims:
        s = vc.get("status", "insufficient")
        counts[s] = counts.get(s, 0) + 1
    return counts


def _is_claim_required(claim_id: str, claims: list) -> bool:
    for c in claims:
        if c["id"] == claim_id:
            return c.get("required_to_answer", True)
    return True


def _format_verification_items(verified_claims: list, claims: list) -> list:
    icons = {
        "supported": "✅",
        "contradicted": "❌",
        "insufficient": "⚠️",
        "conditionally_supported": "🔶",
    }
    items = []
    for vc in verified_claims:
        status = vc.get("status", "insufficient")
        icon = icons.get(status, "❓")
        cid = vc.get("claim_id", "?")
        desc = ""
        for c in claims:
            if c["id"] == cid:
                desc = c["description"][:80]
                break
        missing = vc.get("missing_conditions", [])
        missing_str = f" | lacunas: {', '.join(missing[:2])}" if missing else ""
        items.append(f"{icon} {cid}: {status} — {desc}{missing_str}")
    return items

import json
import logging
import re
from typing import Any

from pathyderm.agents.agent_tools import AGENT_TOOLS_SCHEMA
from pathyderm.agents.utils import (
    _extract_answer_from_leaked_text,
    _is_garbage_text,
    _resolve_evidence_ids,
)
from pathyderm.generation.post_processor import sanitize_final_answer


async def execute_recovery_sequence(
    final_answer: str | None,
    client: Any,
    messages: list,
    model_name: str,
    memory: Any,
    query: str,
    _build_completion_args: callable,
    _prof_start: callable,
    _prof_end: callable,
    agent_logger: logging.Logger,
    _ae_time: Any,
    abstain_reason: str | None = None,
) -> tuple[str, list, float]:
    """
    Try to force a final response in case the agent's iterations have worn out
    without using the `submit_answer` tool. Try, in order:
    1. Force LLM to respond with tool_choice = submit_answer.
    2. Rescue a lost textual response in the history (readed text).
    3. Fallback for a direct flow of non-agentic RAG.

    When `abstain_reason` is passed (e.g. "semantic_doom_loop"), jumps all
    fallbacks and returns honest abstention. Fallbacks tend to capture
    history hallucinations or amplify them via direct RAG, then for cases
    where we know the loop has been contaminated, abstain is SOTA.
    """
    final_citations = []
    final_confidence = 0.0

    if final_answer:
        return final_answer, final_citations, final_confidence

    # Guard: if the caller detected contaminated loop (e.g. semantic doom), abstain
    # honestly — the history already contains hallucination and fallbacks only get worse.
    if abstain_reason:
        agent_logger.warning(
            f"[Recovery] Abstenção honesta acionada (reason={abstain_reason}). "
            f"Pulando fallbacks para não amplificar alucinação do histórico."
        )
        return (
            "Não consegui confirmar uma resposta com base nos documentos disponíveis "
            "e o agente detectou padrões de raciocínio circular. Tente reformular a "
            "pergunta com termos mais específicos (ex: nome completo, número do "
            "documento, data exata) para que a busca retorne evidências diretas.",
            [],
            0.0,
        )

    _force_t = _ae_time.time()
    agent_logger.warning(
        "[⏱ ForceSubmit] Agente esgotou iterações. Tentando forçar resposta final."
    )
    try:
        submit_only_tools = [
            t for t in AGENT_TOOLS_SCHEMA if t["function"]["name"] == "submit_answer"
        ]

        # --- Context Enrichment: inject retrieved_context_data ---
        _rcd = memory.scratchpad.get("retrieved_context_data", {})
        if _rcd:
            _seen_content = set()
            _ctx_parts = []
            for _rcd_key, _rcd_item in _rcd.items():
                _rcd_cid = str(_rcd_item.get("citation_id") or _rcd_item.get("id") or _rcd_key)
                _rcd_content = str(_rcd_item.get("content", ""))[:1500]
                if not _rcd_content or _rcd_content in _seen_content:
                    continue
                _seen_content.add(_rcd_content)
                _rcd_fn = _rcd_item.get("filename") or "Documento"
                _ctx_parts.append(f"[E{_rcd_cid}] ({_rcd_fn}):\n{_rcd_content}")
            if _ctx_parts:
                _evidence_block = "\n---\n".join(_ctx_parts[:12])
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "[EVIDÊNCIA RECUPERADA — Leia com atenção antes de responder]\n\n"
                            + _evidence_block
                        ),
                    }
                )
                agent_logger.info(
                    f"[ForceSubmit] Injetando {len(_ctx_parts[:12])} docs do retrieved_context_data "
                    f"({sum(len(p) for p in _ctx_parts[:12]):,} chars) no prompt."
                )

        messages.append(
            {
                "role": "user",
                "content": "Suas iterações acabaram. Você DEVE chamar 'submit_answer' IMEDIATAMENTE. Responda com base nas EVIDÊNCIAS ACIMA. NÃO diga que não encontrou se a informação estiver nos trechos. Lembre-se de citar [EX] onde X é o ID do documento.",
            }
        )
        _sp_forced = _prof_start(
            "LLM Forced Response",
            "Orquestrador",
            "llm_forced",
            "iterations_exhausted",
        )

        forced_msg = None
        for _tc_mode in [
            {"type": "function", "function": {"name": "submit_answer"}},
            "auto",
        ]:
            try:
                forced_response = await client.chat.completions.create(
                    messages=messages,
                    tools=submit_only_tools,
                    tool_choice=_tc_mode,
                    **_build_completion_args(model_name),
                )
                if not forced_response.choices:
                    agent_logger.warning("Forced submit: choices=None, tentando próximo modo")
                    continue
                forced_msg = forced_response.choices[0].message
                break
            except Exception as tc_err:
                err_str = str(tc_err).lower()
                if (
                    "forced function" in err_str
                    or "mode = any" in err_str
                    or "not supported" in err_str
                ):
                    agent_logger.warning(
                        f"Modelo não suporta tool_choice forçado. Degradando para 'auto': {tc_err}"
                    )
                    continue
                raise

        if forced_msg:
            _prof_end(_sp_forced, f"has_tool_calls={bool(forced_msg.tool_calls)}")
            if forced_msg.tool_calls:
                forced_args = json.loads(forced_msg.tool_calls[0].function.arguments)
                final_answer = forced_args.get("answer", "")
                final_answer = sanitize_final_answer(final_answer, memory.source_registry)
                final_citations = forced_args.get("citations", [])
                final_confidence = forced_args.get("confidence", 0.0)
                agent_logger.info(
                    f"[⏱ ForceSubmit] Resposta forçada obtida em {_ae_time.time() - _force_t:.2f}s, confiança={final_confidence}"
                )
            elif forced_msg.content:
                agent_logger.info(
                    "Modelo respondeu texto direto no force-submit. Aceitando como resposta."
                )
                raw_forced_text = forced_msg.content.strip()
                leaked_f = _extract_answer_from_leaked_text(raw_forced_text)
                if leaked_f:
                    final_answer = leaked_f["answer"]
                    final_citations = leaked_f["citations"]
                    final_confidence = leaked_f["confidence"]
                else:
                    clean_forced = re.sub(
                        r"<think>.*?(?:</think>|$)",
                        "",
                        raw_forced_text,
                        flags=re.IGNORECASE | re.DOTALL,
                    ).strip()
                    if not clean_forced or len(clean_forced) < 15 or _is_garbage_text(clean_forced):
                        agent_logger.warning(
                            "Force-submit retornou puramente raciocínio interno. Rejeitando para acionar RAG Fallback."
                        )
                        final_answer = ""
                    else:
                        final_answer = raw_forced_text
                    final_citations = []
                    final_confidence = 0.3

                if final_answer:
                    final_answer = sanitize_final_answer(final_answer, memory.source_registry)
        else:
            _prof_end(_sp_forced, "all attempts failed")
    except Exception as e:
        agent_logger.error(f"Falha ao forçar resposta: {e}")

    # Fallback 2: Recover from message history (with relevance guard)
    #
    # Bug context fixed here: when the commit returns answer=""after
    # truncations + drift, fallback picked up ANY assistant message with
    # non-empty content — including meta fragments like "Continuing with the
    # research based on previous results" which contain nothing of the
    # The user saw it as an answer, thinking it was an attempt
    # Now we validate: the recovered text has to contain at least 1
    # token ≥5 chars of the Query (name or central concept)
    # falls into the next fallbacks (direct RAG) or abstains.
    import re as _re_rec

    _query_tokens = {
        w.lower() for w in _re_rec.findall(r"\b[\wÀ-ÿ]{5,}\b", query or "") if not w.isdigit()
    }
    if not final_answer:
        for m in reversed(messages):
            if isinstance(m, dict) and m.get("role") == "assistant" and m.get("content"):
                hist_text = m["content"].strip()
                if _is_garbage_text(hist_text):
                    agent_logger.debug(f"História descartada (garbage): {hist_text[:80]}")
                    continue

                # Relevance guard: the msg of history needs to mention by
                # minus 1 content token of the query, otherwise it is meta/fragmento.
                if _query_tokens:
                    _hist_lower = hist_text.lower()
                    _hit = any(t in _hist_lower for t in _query_tokens)
                    if not _hit:
                        agent_logger.debug(
                            f"[Recovery] História descartada (sem relação com a query): "
                            f"{hist_text[:80]!r}"
                        )
                        continue

                leaked_h = _extract_answer_from_leaked_text(hist_text)
                if leaked_h:
                    final_answer = leaked_h["answer"]
                    final_citations = leaked_h["citations"]
                    final_confidence = leaked_h["confidence"]
                else:
                    final_answer = hist_text
                    final_confidence = 0.2
                agent_logger.info(
                    f"Recuperando resposta textual do histórico ({len(final_answer)} chars)"
                )
                break

    # Fallback 3: RAG Fallback Direto
    if not final_answer:
        retrieved_data = memory.scratchpad.get("retrieved_context_data", {})
        if retrieved_data:
            agent_logger.warning(
                f"Agent loop exhausted. Falling back to direct RAG with {len(retrieved_data)} retrieved items."
            )
            seen_ids = set()
            context_parts = []
            for key, item in retrieved_data.items():
                item_id = id(item)
                if item_id in seen_ids:
                    continue
                seen_ids.add(item_id)
                cid = str(item.get("citation_id") or item.get("id") or key)
                content = str(item.get("content", ""))[:2000]
                fn = item.get("filename") or "Documento"
                context_parts.append(f"[E{cid}] ({fn}):\n{content}")

            rag_context = "\n\n---\n\n".join(context_parts[:10])
            try:
                rag_prompt = (
                    f"Responda de modo extremamente CONCISO. Vá direto ao ponto.\n"
                    f"REGRAS:\n"
                    f"1. NÃO disserte, use 1 ou 2 sintéticos parágrafos.\n"
                    f"2. NUNCA use as palavras 'Documento X' nem exiba identificadores brutos.\n"
                    f"3. Cite [EX] apenas no fim da frase.\n\n"
                    f"Documentos Disponíveis:\n{rag_context}\n\n"
                    f"Pergunta: {query}\n\n"
                    f"Resposta Direta:"
                )
                rag_resp = await client.chat.completions.create(
                    **{
                        **_build_completion_args(model_name),
                        "messages": [
                            {
                                "role": "system",
                                "content": "Você é um oráculo direto. NÃO justifique sua resposta. Forneça o fato nu e cru citando [EX] no final.",
                            },
                            {"role": "user", "content": rag_prompt},
                        ],
                        "tools": None,
                        "tool_choice": None,
                        "temperature": 0.1,
                        "max_tokens": 1000,
                    }
                )
                if rag_resp.choices and rag_resp.choices[0].message.content:
                    final_answer = rag_resp.choices[0].message.content.strip()
                    final_answer = _resolve_evidence_ids(final_answer, memory.source_registry)
                    final_confidence = 0.6
                    agent_logger.info(f"[⏱ RAG Fallback] {len(final_answer)} chars produzidos")
            except Exception as e:
                agent_logger.error(f"RAG fallback failed: {e}")

    if not final_answer:
        final_answer = "Não foi possível gerar uma resposta. Tente reformular a pergunta ou desativar o modo agente."

    return final_answer, final_citations, final_confidence

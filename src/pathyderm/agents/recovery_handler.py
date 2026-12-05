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
    Try to force a final response in case the agent's iterations ran out
    without using the `submit_answer` tool. Tries, in order:
    1. Force LLM to respond with tool_choice = submit_answer.
    2. Rescue a lost textual response in the history (leaked text).
    3. Fallback to a direct non-agentic RAG flow.

    When `abstain_reason` is passed (e.g. "semantic_doom_loop"), skips all
    fallbacks and returns an honest abstention. Fallbacks tend to capture
    history hallucinations or amplify them via direct RAG, so for cases
    where we know the loop has been contaminated, abstaining is SOTA.
    """
    final_citations = []
    final_confidence = 0.0

    if final_answer:
        return final_answer, final_citations, final_confidence

    # Guard: if the caller detected contaminated loop (e.g. semantic doom), abstain
    # honestly — the history already contains hallucination and fallbacks only get worse.
    if abstain_reason:
        agent_logger.warning(
            f"[Recovery] Honest abstention triggered (reason={abstain_reason}). "
            f"Skipping fallbacks so as not to amplify history hallucination."
        )
        return (
            "I could not confirm an answer based on the available documents "
            "and the agent detected circular reasoning patterns. Try rephrasing the "
            "question with more specific terms (e.g.: full name, document "
            "number, exact date) so the search returns direct evidence.",
            [],
            0.0,
        )

    _force_t = _ae_time.time()
    agent_logger.warning(
        "[⏱ ForceSubmit] Agent exhausted iterations. Trying to force a final answer."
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
                _rcd_fn = _rcd_item.get("filename") or "Document"
                _ctx_parts.append(f"[E{_rcd_cid}] ({_rcd_fn}):\n{_rcd_content}")
            if _ctx_parts:
                _evidence_block = "\n---\n".join(_ctx_parts[:12])
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            "[RETRIEVED EVIDENCE — Read carefully before answering]\n\n"
                            + _evidence_block
                        ),
                    }
                )
                agent_logger.info(
                    f"[ForceSubmit] Injecting {len(_ctx_parts[:12])} docs from retrieved_context_data "
                    f"({sum(len(p) for p in _ctx_parts[:12]):,} chars) into the prompt."
                )

        messages.append(
            {
                "role": "user",
                "content": "Your iterations are over. You MUST call 'submit_answer' IMMEDIATELY. Answer based on the EVIDENCE ABOVE. DO NOT say you did not find it if the information is in the excerpts. Remember to cite [EX] where X is the document ID.",
            }
        )
        _sp_forced = _prof_start(
            "LLM Forced Response",
            "Orchestrator",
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
                    agent_logger.warning("Forced submit: choices=None, trying next mode")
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
                        f"Model does not support forced tool_choice. Degrading to 'auto': {tc_err}"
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
                    f"[⏱ ForceSubmit] Forced answer obtained in {_ae_time.time() - _force_t:.2f}s, confidence={final_confidence}"
                )
            elif forced_msg.content:
                agent_logger.info(
                    "Model answered with direct text in force-submit. Accepting it as the answer."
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
                            "Force-submit returned purely internal reasoning. Rejecting to trigger RAG Fallback."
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
        agent_logger.error(f"Failed to force answer: {e}")

    # Fallback 2: Recover from message history (with relevance guard)
    #
    # Bug context fixed here: when the submit returns answer="" after
    # truncations + drift, the fallback picked up ANY assistant message with
    # non-empty content — including meta fragments like "Continuing with the
    # research based on previous results" which contain nothing of the
    # answer. The user saw it as an answer.
    # Now we validate: the recovered text has to contain at least 1
    # token ≥5 chars of the Query (name or central concept); otherwise it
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
                    agent_logger.debug(f"History discarded (garbage): {hist_text[:80]}")
                    continue

                # Relevance guard: the history msg needs to mention at
                # least 1 content token of the query, otherwise it is meta/fragment.
                if _query_tokens:
                    _hist_lower = hist_text.lower()
                    _hit = any(t in _hist_lower for t in _query_tokens)
                    if not _hit:
                        agent_logger.debug(
                            f"[Recovery] History discarded (unrelated to the query): "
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
                    f"Recovering textual answer from history ({len(final_answer)} chars)"
                )
                break

    # Fallback 3: Direct RAG Fallback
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
                fn = item.get("filename") or "Document"
                context_parts.append(f"[E{cid}] ({fn}):\n{content}")

            rag_context = "\n\n---\n\n".join(context_parts[:10])
            try:
                rag_prompt = (
                    f"Answer in an extremely CONCISE way. Go straight to the point.\n"
                    f"RULES:\n"
                    f"1. DO NOT write an essay, use 1 or 2 concise paragraphs.\n"
                    f"2. NEVER use the words 'Document X' nor display raw identifiers.\n"
                    f"3. Cite [EX] only at the end of the sentence.\n\n"
                    f"Available Documents:\n{rag_context}\n\n"
                    f"Question: {query}\n\n"
                    f"Direct Answer:"
                )
                rag_resp = await client.chat.completions.create(
                    **{
                        **_build_completion_args(model_name),
                        "messages": [
                            {
                                "role": "system",
                                "content": "You are a direct oracle. DO NOT justify your answer. Provide the bare, raw fact citing [EX] at the end.",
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
                    agent_logger.info(f"[⏱ RAG Fallback] {len(final_answer)} chars produced")
            except Exception as e:
                agent_logger.error(f"RAG fallback failed: {e}")

    if not final_answer:
        final_answer = (
            "Could not generate an answer. Try rephrasing the question or disabling agent mode."
        )

    return final_answer, final_citations, final_confidence

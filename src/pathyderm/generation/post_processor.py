"""
Orchestrator Slice 3+4: Post-Processor — Submit Answer Validation Pipeline
==========================================================================
Extracted from agent_engine.py (L1746-L2363).

Encapsulates the entire submit_answer processing chain:
  Phase 0: Devil's Advocate (programmatic challenge)
  Phase 1: Ground Truth (L3 fact contradiction check)
  Phase 1b: L3 Verification Re-routing
  Phase 2: Citation Validation (anti-hallucination ID check)
  Phase 2b: Grouped citation expansion
  Phase 3: Actor-Critic (L4 red-team dual check)
  Phase 3b: Confidence Guardrail
  Final: Answer sanitization and inline citation sync
"""

import json
import logging
import re
import time as _ae_time

from pathyderm.agents.utils import (
    _extract_document_ids,
    _resolve_evidence_ids,
)
from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
)

agent_logger = logging.getLogger("PathRAG_Agent")


# ──────────────────────────── Trace Builder ────────────────────────────


def build_trace_items(t_name: str, t_args: dict) -> list[str]:
    """Build descriptive UI trace items for a given tool call."""
    from pathyderm.agents.utils import _sanitize_structured_args

    items = []
    if t_name == "rag_search":
        items.append(f'🔎 Target: "{t_args.get("query", "")[:80]}"')
        items.append("📡 Engine: Semantic Vector Search + Free Text")
        if t_args.get("top_k"):
            items.append(f"📊 Returns: Top {t_args['top_k']} blocks/excerpts")
    elif t_name == "pathrag_search":
        items.append(f'🕸️ Target: "{t_args.get("query", "")[:80]}"')
        items.append("📡 Engine: Connected Entity Graph + Vector")
        if t_args.get("top_k"):
            items.append(f"📊 Limit: Top {t_args['top_k']} connections/nodes")
    elif t_name in ("keyword_search", "exact_search"):
        items.append(f'🎯 Text Query: "{t_args.get("query", "")[:80]}"')
    elif t_name == "grep_search_db":
        items.append(f'🔎 Regex: "{t_args.get("regex_pattern", "")[:60]}"')
        if t_args.get("mode"):
            items.append(f"🎛️ Strategy: {t_args['mode']}")
    elif t_name == "sql_query":
        items.append(f"🗃️ SQL Query: {t_args.get('query', '')[:80]}")
    elif t_name == "read_document":
        items.append(f"📖 Target Identifier: {t_args.get('document_id', '')}")
        if t_args.get("offset_chars"):
            items.append(f"📍 Temporal/Spatial Marker (Offset): {t_args['offset_chars']}")
    elif t_name == "spawn_worker":
        t_args = _sanitize_structured_args(t_args)
        items.append(f"🤖 Mission Scope: {t_args.get('prompt', t_args.get('task', ''))[:80]}")
    elif t_name in ("locate_section", "inspect_document"):
        items.append(f'📌 Mapped Section Scan: "{t_args.get("section_hint", "")[:60]}"')
    elif t_name == "read_chunk_detail":
        items.append(f"🔬 Focused Excerpt Identifier: {t_args.get('chunk_id', '')}")
    elif t_name == "run_python":
        _code_preview = t_args.get("code", "")[:80].replace("\n", " ")
        items.append(f"🐍 Instruction (Code): {_code_preview}")
        _doc_ids = t_args.get("document_ids", [])
        if _doc_ids:
            items.append(f"📚 Context injected into memory: {len(_doc_ids)} preloaded docs")
    elif t_name == "submit_answer":
        if _reasoning := t_args.get("internal_reasoning"):
            _reason_clipped = _reasoning if len(_reasoning) < 150 else _reasoning[:147] + "..."
            items.append(f"🧠 Latent Conclusion: {_reason_clipped}")
        score = t_args.get("confidence_score", t_args.get("confidence", "?"))
        saf_emoji = "✅" if str(score) > "0.7" else "⚠️"
        items.append(f"{saf_emoji} Certainty Check (Score): {score}")
    else:
        for k, v in list(t_args.items())[:2]:
            items.append(f"🔸 {k.capitalize()}: {str(v)[:60]}")
    return items


# ──────────────────────────── Phase 0: Devil's Advocate ────────────────────────────


def should_trigger_devils_advocate(
    memory,
    iteration: int,
    t_args: dict,
    est_params_b: float = 0.0,
) -> bool:
    """Decide if the Devil's Advocate challenge should block the submit.

    Never fires for models <2B (Qwen 0.5-1.5B, Gemma-2B, Phi-2, etc.).
    In small models, the Devil's Advocate prompt (which mentions "amendments",
    "counterexamples", "refutation") becomes a SEED of hallucination instead of correction:
    the model starts inventing entities it needs to refute (e.g. "R$10.000
    as an amendment" that never existed in the query).
    Thread 350dbb74 (Qwen 0.75B) — DA caused a semantic loop in 3 iters.
    """
    if 0 < est_params_b < 2:
        return False

    _has_been_challenged = memory.scratchpad.get("_devil_advocate_triggered", False)
    _is_early_iteration = iteration <= 4

    _answer_text = t_args.get("answer", "")
    _answer_confidence = t_args.get("confidence", 0.0)
    _has_concrete_citations = bool(
        re.search(r"\[E\d+\|", _answer_text) or re.search(r"\[id_doc:\d+", _answer_text)
    )
    # REFUTATION_PHASE enforcement: only allow skipping if the agent has executed
    # >= 2 searches. With only 1 search, strong citations can be confirmation
    # bias — the first source found was cited without trying to contradict it.
    _has_multiple_searches = len(getattr(memory, "search_queries", [])) >= 2
    _skip_challenge = (
        _has_concrete_citations and _answer_confidence >= 0.85 and _has_multiple_searches
    )

    return not _has_been_challenged and _is_early_iteration and not _skip_challenge


def build_devils_advocate_response(tc_id: str, iteration: int) -> tuple[dict, str]:
    """Returns (tool_result_msg, trace_json_str) for Devil's Advocate intervention."""
    tool_result = {
        "role": "tool",
        "tool_call_id": tc_id,
        "name": "submit_answer",
        "content": (
            "ATTENTION (SCIENTIFIC METHOD): Your initial answer was intercepted by System Security.\n"
            "Before submitting the definitive answer, decide whether your FASE_DE_REFUTAÇÃO was truly carried out honestly.\n"
            "Evaluate mentally:\n"
            "1. Does my submission carry the bias of the first confirmation search?\n"
            "2. Did I explicitly and actively call a tool to prove the opposite scenario (exceptions, revocations, amendments or another document)?\n\n"
            "REQUIRED ACTION:\n"
            "- If you filled in the scratchpad but did NOT make a tool call in your FASE_DE_REFUTAÇÃO to search for counterexamples: Do that search now.\n"
            "- If you have already REFUTED THE COUNTEREXAMPLE using a formal tool: call 'submit_answer' again filling in the final synthesis."
        ),
    }
    trace = (
        json.dumps(
            {
                "type": "thinking",
                "step": {
                    "id": f"dev_adv_{iteration}",
                    "type": "reasoning",
                    "title": "🛡️ Triggering Adversarial Analysis Protocol (Forced Review)",
                    "status": "in_progress",
                    "items": [
                        "The system forced the model to question its own accuracy and the granularity of the answer before final submission."
                    ],
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )
    return tool_result, trace


# ──────────────────────────── Phase 1: Ground Truth (L3) ────────────────────────────


async def run_ground_truth_validation(
    memory,
    t_args: dict,
    iteration: int,
    temp_model_func,
) -> list[dict]:
    """Run L3 Ground Truth validation against discovered facts.
    Returns list of warning dicts (empty = clean)."""
    _l3_warnings = []
    if not memory.scratchpad.get("discovered_facts"):
        return _l3_warnings

    final_answer_preview = t_args.get("final_answer", t_args.get("answer", ""))
    _answer_tokens = (
        set(re.findall(r"\w{3,}", final_answer_preview.lower())) if final_answer_preview else set()
    )
    _relevant_facts = (
        [
            f
            for f in memory.scratchpad["discovered_facts"][-5:]
            if _answer_tokens & set(re.findall(r"\w{3,}", f.lower()))
        ]
        if _answer_tokens
        else memory.scratchpad["discovered_facts"][-5:]
    )

    if not _relevant_facts:
        agent_logger.info(
            "[L3 Ground Truth] No facts relevant to the submitted answer — skipping validation."
        )
        return _l3_warnings

    agent_logger.info(
        f"[⏱ L3 Ground Truth] Starting validation... ({len(_relevant_facts)} relevant facts out of {len(memory.scratchpad['discovered_facts'])} total)"
    )
    log_citation_event(
        "ground_truth_start",
        iteration=iteration,
        relevant_fact_count=len(_relevant_facts),
        relevant_facts=_relevant_facts,
        citations_payload=t_args.get("citations", []),
    )
    _l3_t = _ae_time.time()
    _original_facts = memory.scratchpad["discovered_facts"]
    try:
        import asyncio

        memory.scratchpad["discovered_facts"] = _relevant_facts
        _l3_warnings = await asyncio.wait_for(
            memory.validate_ground_truth(temp_model_func, str(t_args.get("citations", []))),
            timeout=45.0,
        )
    except Exception as e:
        if "TimeoutError" in type(e).__name__:
            agent_logger.warning(
                "[L3 Ground Truth] TIMEOUT after 45s — skipping validation to avoid blocking the UI."
            )
            log_citation_event(
                "ground_truth_timeout",
                level="warning",
                iteration=iteration,
                timeout_seconds=45,
                relevant_facts=_relevant_facts,
            )
        else:
            agent_logger.warning(f"[L3 Ground Truth] Error: {e}")
        _l3_warnings = []
    finally:
        memory.scratchpad["discovered_facts"] = _original_facts

    agent_logger.info(
        f"[⏱ L3 Ground Truth] {_ae_time.time() - _l3_t:.2f}s — warnings={len(_l3_warnings)}"
    )
    log_citation_event(
        "ground_truth_complete",
        iteration=iteration,
        warning_count=len(_l3_warnings),
        warnings=_l3_warnings,
    )
    return _l3_warnings


def build_l3_reroute_response(tc_id: str, iteration: int, _l3_warnings: list) -> tuple[dict, str]:
    """Build tool result and trace for L3 contradiction re-routing."""
    _contradiction_details = " | ".join(w.get("warning", "")[:100] for w in _l3_warnings)
    tool_result = {
        "role": "tool",
        "tool_call_id": tc_id,
        "name": "submit_answer",
        "content": (
            f"ATTENTION: Fact validation (L3 Ground Truth) detected INCONSISTENCIES in your answer:\n"
            f"{_contradiction_details}\n\n"
            f"You MUST fix these inconsistencies before submitting. "
            f"Review the facts in your Scratchpad and call 'submit_answer' again with the corrected answer."
        ),
    }
    trace = (
        json.dumps(
            {
                "type": "thinking",
                "step": {
                    "id": f"l3_reroute_{iteration}",
                    "type": "reasoning",
                    "title": "⚠️ L3 Validation: Contradictions detected — correcting...",
                    "status": "in_progress",
                    "items": [w.get("warning", "")[:150] for w in _l3_warnings],
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )
    return tool_result, trace


# ──────────────────────────── Phase 2: Answer Sanitization ────────────────────────────


def sanitize_final_answer(raw_answer: str, source_registry: dict) -> str:
    """Apply all sanitization passes to the final answer text."""
    import ast

    final_answer = raw_answer.strip()

    # F-pre: Small models (Qwen 4B, Gemma 2B) often generate
    # literal escape sequences ('\\n') instead of real newlines.
    # The UI displays literal '\n\n' where it should insert a paragraph break.
    # Sanitize first of all so that the rest of the pipeline operates on clean text.
    if "\\n" in final_answer:
        final_answer = final_answer.replace("\\n", "\n")

    # F0: Parse array-escaped answers
    try:
        if final_answer.startswith("[") and final_answer.endswith("]"):
            parsed = ast.literal_eval(final_answer)
            if isinstance(parsed, list):
                final_answer = "\n\n".join(str(item) for item in parsed)
    except Exception:
        pass

    fallback_match = re.match(r'^\[\s*[\'"](.+?)[\'"]\s*\]$', final_answer, re.DOTALL)
    if fallback_match:
        final_answer = fallback_match.group(1).strip()

    # Convert (E...) to [E...]
    final_answer = re.sub(r"\((E[^)]+)\)", r"[\1]", final_answer)
    final_answer = final_answer.replace("[[E", "[E").replace("]]", "]")

    # F0-b: Strip leaked structured sections
    final_answer = re.sub(
        r"\n\s*##\s*(?:Citaç[õo]es|Resposta\s+[Ff]inal|Fontes|References|Citations|Final\s+Answer|Resumo|Confian[çc]a|Citaç[õo]es\s+Referenciadas|Conclus[ãa]o)\b.*",
        "",
        final_answer,
        flags=re.IGNORECASE | re.DOTALL,
    ).strip()
    # Strip ```json code blocks
    final_answer = re.sub(
        r"```(?:json)?\s*\[?\s*\{.*$",
        "",
        final_answer,
        flags=re.DOTALL,
    ).strip()
    # Strip abstention markers
    final_answer = re.sub(
        r"⚠️\s*\*?\[Afirmação sem citação verificada\]\*?\s*",
        "",
        final_answer,
    ).strip()

    # Phase 2: Evidence ID Resolution
    final_answer = _resolve_evidence_ids(final_answer, source_registry)

    # Phase 2b: Expand grouped citations [E0, E1] → [E0] [E1]
    def _expand_grouped_citations(text):
        def _expander(m):
            raw_ids = m.group(1)
            parts = [p.strip() for p in raw_ids.split(",") if p.strip()]
            if len(parts) > 1:
                return " ".join(f"[{p}]" for p in parts)
            return m.group(0)

        return re.sub(r"\[(E\d+(?:,\s*E\d+)*)\]", _expander, text)

    final_answer = _expand_grouped_citations(final_answer)

    return final_answer


# ──────────────────────────── Phase 2c: Citation Validation ────────────────────────────


def validate_citations(
    final_answer: str,
    valid_ids: set,
    messages: list,
    memory,
    iteration: int,
) -> tuple[list[str], list[str]]:
    """Extract citations and find violations.
    Returns (expanded_citations, violations)."""
    citations = re.findall(r"\[(E\d+(?:,\s*E\d+)*)(?:\||\])", final_answer)
    expanded_citations = []
    for c in citations:
        for part in c.split(","):
            part = part.strip()
            if part:
                expanded_citations.append(part)
    violations = [c for c in expanded_citations if c not in valid_ids]
    log_citation_event(
        "submit_answer_citation_validation",
        iteration=iteration,
        extracted_citations=expanded_citations,
        violations=violations,
        valid_ids=sorted(valid_ids),
    )
    return expanded_citations, violations


def collect_valid_ids(memory, messages: list) -> set:
    """Collect valid document IDs from scratchpad + messages."""
    valid_ids = set()
    if "valid_document_ids" in memory.scratchpad:
        valid_ids.update(memory.scratchpad["valid_document_ids"])
    for history_msg in messages:
        if history_msg.get("role") == "tool":
            valid_ids.update(_extract_document_ids(str(history_msg.get("content", ""))))
    return valid_ids


# ──────────────────────────── Phase 3: Actor-Critic (L4) ────────────────────────────


async def run_actor_critic(
    memory,
    global_config: dict,
    iteration: int,
    effective_max_iterations: int,
    final_answer: str,
    original_query: str,
    temp_model_func,
    tc_id: str,
) -> tuple[dict, str, bool] | None:
    """Run L4 Actor-Critic + Overlooked Evidence dual check.
    Returns None if approved, or (tool_result, trace, should_block) if blocked."""
    _enable_actor_critic = global_config.get("enable_actor_critic", True)
    if not (
        _enable_actor_critic
        and iteration < effective_max_iterations - 1
        and not memory.scratchpad.get("_critic_rerouted", False)
        and final_answer
    ):
        return None

    memory.scratchpad["_critic_rerouted"] = True
    agent_logger.info(
        "[L4 Actor-Critic] Starting dual evaluation: Devil's Advocate + Overlooked Evidence..."
    )
    _l4_t = _ae_time.time()

    import asyncio

    try:
        _l4a_coro = memory.evaluate_alternative_hypotheses(
            temp_model_func, original_query, final_answer
        )
        _l4b_coro = memory.check_overlooked_evidence(
            temp_model_func,
            original_query,
            final_answer,
            source_registry=memory.source_registry,
        )

        _l4a_res, _l4b_res = await asyncio.wait_for(
            asyncio.gather(_l4a_coro, _l4b_coro),
            timeout=30.0,
        )

        _severity_a = _l4a_res.get("severity", 0)
        _doubt_a = _l4a_res.get("doubt", "")
        _severity_b = _l4b_res.get("severity", 0)
        _doubt_b = _l4b_res.get("doubt", "")
        _overlooked = _l4b_res.get("overlooked_entities", [])

        # Differentiated thresholds:
        # L4a (speculative hypothesis) → only blocks at severity >= 7
        #   (hypotheses without documentary basis should be below that)
        # L4b (evidence ignored in sources) → blocks at >= 5
        #   (omitting data that is already in the documents is more serious)
        _L4A_BLOCK_THRESHOLD = 7
        _L4B_BLOCK_THRESHOLD = 5

        _should_block_a = _severity_a >= _L4A_BLOCK_THRESHOLD
        _should_block_b = _severity_b >= _L4B_BLOCK_THRESHOLD
        _should_block = _should_block_a or _should_block_b

        # Effective severity: respects the differentiated thresholds
        _severity = (
            max(
                _severity_a if _should_block_a else 0,
                _severity_b if _should_block_b else 0,
            )
            if _should_block
            else max(_severity_a, _severity_b)
        )
        _winning_check = (
            "L4a (hypotheses)"
            if _should_block_a and not _should_block_b
            else "L4b (overlooked evidence)"
        )

        _doubt_parts = []
        if _doubt_a and _severity_a >= 3:
            _doubt_parts.append(f"[Alternative hypothesis] {_doubt_a}")
        if _doubt_b and _severity_b >= 3:
            overlooked_str = ", ".join(_overlooked[:5]) if _overlooked else ""
            suffix = f" (omitted entities: {overlooked_str})" if overlooked_str else ""
            _doubt_parts.append(f"[Overlooked evidence] {_doubt_b}{suffix}")
        _doubt = " | ".join(_doubt_parts) if _doubt_parts else _doubt_a or _doubt_b

        agent_logger.info(
            f"[L4 Dual Check] L4a={_severity_a}/10 (threshold={_L4A_BLOCK_THRESHOLD}), "
            f"L4b={_severity_b}/10 (threshold={_L4B_BLOCK_THRESHOLD}), "
            f"block={'YES' if _should_block else 'NO'} ({_winning_check}). "
            f"Overlooked entities: {_overlooked}"
        )

        if _should_block:
            agent_logger.warning(
                f"[L4 Actor-Critic] Answer blocked. Severity: {_severity}/10. Doubt: {_doubt}"
            )

            if _severity_b >= _severity_a and _overlooked:
                _block_msg = (
                    f"🚨 COMPLETENESS AUDITOR ALERT: Your preliminary answer was blocked.\n"
                    f"Reason (Severity {_severity}/10): {_doubt}\n\n"
                    f"The following key pieces of information appeared in the retrieved excerpts but were OMITTED from the answer: {', '.join(_overlooked[:5])}\n\n"
                    f"Check whether you are leaving out relevant information that was already retrieved. "
                    f"If necessary, use exact_search or read_document to confirm this data "
                    f"BEFORE submitting the answer again."
                )
            else:
                _block_msg = (
                    f"🚨 CRITICAL AUDITOR ALERT: Your preliminary answer was temporarily blocked.\n"
                    f"Reason (Severity {_severity}/10): {_doubt}\n\n"
                    f"IMMEDIATELY run a new search (pathrag_search, exact_search or read_document) "
                    f"to investigate or resolve this alternative doubt BEFORE trying to submit the answer again."
                )

            tool_result = {
                "role": "tool",
                "tool_call_id": tc_id,
                "name": "submit_answer",
                "content": _block_msg,
            }

            _ui_title = (
                "⚠️ Auditor detected overlooked information in the sources"
                if _severity_b >= _severity_a
                else "⚠️ Critical Auditor blocked the answer"
            )
            trace = (
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"l4_critic_{iteration}",
                            "type": "reasoning",
                            "title": _ui_title,
                            "status": "in_progress",
                            "items": [f"Severity {_severity}/10: {_doubt[:150]}"],
                        },
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
            return tool_result, trace, True  # should_block=True

    except Exception as e:
        if "TimeoutError" in type(e).__name__:
            agent_logger.warning("[L4 Actor-Critic] TIMEOUT after 30s — ignoring critique.")
        else:
            agent_logger.warning(f"[L4 Actor-Critic] Failure ignored: {e}")

    agent_logger.info(f"[⏱ L4 Actor-Critic] {_ae_time.time() - _l4_t:.2f}s")
    return None  # Approved


# ──────────────────────────── Phase 3b: Confidence Guardrail ────────────────────────────


def check_confidence_gate(
    t_args: dict,
    final_answer: str,
    memory,
    iteration: int,
    max_iterations: int,
    tc_id: str,
) -> dict | None:
    """Check if confidence is too low for cited answer.
    Returns tool_result if blocked, None if approved."""
    _submitted_conf = t_args.get("confidence_score", t_args.get("confidence", 0.0))
    _has_inline_citations = bool(re.search(r"\[E", final_answer))
    if (
        _submitted_conf < 0.15
        and _has_inline_citations
        and iteration < max_iterations - 1
        and not memory.scratchpad.get("_confidence_rerouted")
    ):
        memory.scratchpad["_confidence_rerouted"] = True
        agent_logger.warning(
            f"[ConfidenceGate] Rejecting submit with confidence={_submitted_conf} "
            f"containing citations — forcing additional investigation."
        )
        return {
            "role": "tool",
            "tool_call_id": tc_id,
            "name": "submit_answer",
            "content": (
                f"Your confidence ({_submitted_conf}) is too low for an answer that contains citations. "
                f"This suggests you are not sure about the data. Investigate further with the available "
                f"tools and submit again with higher confidence, or remove the citations "
                f"and state that you did not find conclusive data."
            ),
        }
    return None


# ──────────────────────────── Final: Citation Sync ────────────────────────────


def sync_inline_citations(
    final_answer: str,
    t_args: dict,
    memory,
) -> tuple[list[dict], float]:
    """Sync inline citation IDs with the citations array.
    Returns (final_citations, final_confidence)."""
    final_citations = t_args.get("citations", [])
    # Confidence: prefer the model's value when filled in (> 0).
    # Small models (4B) often omit this field — fall back
    # to a deterministic calculation based on objective signals.
    model_confidence = t_args.get("confidence_score", t_args.get("confidence", 0.0))
    try:
        model_confidence = float(model_confidence)
    except (TypeError, ValueError):
        model_confidence = 0.0

    inline_ids = set(re.findall(r"\[(?:E)?([a-zA-Z0-9_-]+)", final_answer))
    declared_ids = {str(c.get("document_id", "")) for c in final_citations if c.get("document_id")}

    # IDs inline not in declared array → add
    for iid in inline_ids - declared_ids:
        ctx_item = memory.scratchpad.get("retrieved_context_data", {}).get(iid)
        if ctx_item:
            final_citations.append(
                {
                    "source": ctx_item.get("filename", "Unknown"),
                    "document_id": iid,
                }
            )

    # IDs declared but not inline → remove (decorative)
    final_citations = [
        c
        for c in final_citations
        if str(c.get("document_id", "")) in inline_ids or not c.get("document_id")
    ]

    # --- deterministic confidence (fallback when model does not fill) ---
    if model_confidence > 0.0:
        final_confidence = model_confidence
    else:
        # Objective signals:
        _n_citations = len(inline_ids)
        _n_searches = len(memory.scratchpad.get("search_history", []))
        _has_content = len(final_answer.strip()) > 50
        _has_da = memory.scratchpad.get("_devil_advocate_triggered", False)

        if _n_citations >= 2 and _n_searches >= 2:
            final_confidence = 0.85  # Multiple sources + multiple searches
        elif _n_citations >= 1 and _has_content:
            final_confidence = 0.70  # At least 1 valid citation
        elif _has_content:
            final_confidence = 0.50  # Has content but no citations
        else:
            final_confidence = 0.30  # Empty or minimal response

        # Bonus: DA triggered and response survived = high confidence
        if _has_da and _n_citations >= 1:
            final_confidence = min(final_confidence + 0.10, 0.95)

    return final_citations, final_confidence

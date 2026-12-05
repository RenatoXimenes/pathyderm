import contextlib
import re

from pathyderm.generation.citations.citation_logging import (
    log_citation_event,
    summarize_registry,
)
from pathyderm.generation.citations.sources import _safe_citation_id
from pathyderm.lib.utils import logger as agent_logger

# Mapping of technical names → Friendly names for the frontend
_FRIENDLY_TOOL_NAMES = {
    "pathrag_search": "Structured Search (Graph + Vector)",
    "rag_search": "Quick Search (Vector + Text)",
    "keyword_search": "Exact Search (Keyword)",
    "exact_search": "Full Exact Excerpt Search",
    "grep_search_db": "Refined Scan (Regular Expression)",
    "read_document": "Full Document Reading",
    "read_chunk_detail": "Detailed Excerpt Inspection",
    "list_documents": "Repository Mapping (Listing)",
    "locate_section": "Index/Section Mapping",
    "inspect_document": "Topological Navigation",
    "distill_context": "Semantic Context Refinement",
    "sql_query": "Direct Metadata Query (SQL)",
    "spawn_worker": "Delegation (Invoking Specialist)",
    "submit_answer": "Synthesis and Final Answer",
    "submit_worker": "Sub-Agent Report",
    "manage_todos": "Schedule Update",
    "search_worker": "Optimized Collector Agent",
    "run_python": "Sandbox (Data Analysis / Python)",
    "record_findings": "Fact Recording",
}


def _friendly(tool_name: str) -> str:
    """Returns the friendly name of a tool for display on the frontend."""
    return _FRIENDLY_TOOL_NAMES.get(tool_name, tool_name)


_INVERSE_TOOL_MAP = {v.lower().split(" (")[0].strip(): k for k, v in _FRIENDLY_TOOL_NAMES.items()}
_TOOL_CALL_PATTERN = re.compile(
    r"\[([^\[\]\(\)\n]+)\s*\(",
    re.IGNORECASE,
)
_THINKING_PATTERN = re.compile(
    r"^(?:(?:Para|Primeiramente|Vou|Farei|Preciso|Necessito|É necessário|Aguardo)\b)",
    re.IGNORECASE,
)
_RETRY_DELAY_FIELD_RE = re.compile(
    r'"(?:retryDelay|quotaResetDelay)"\s*:\s*"([0-9]+(?:\.[0-9]+)?)s"',
    re.IGNORECASE,
)
_RETRY_DELAY_TEXT_RE = re.compile(
    r"(?:reset\s+after|retry\s+after)\s+([0-9]+(?:\.[0-9]+)?)s",
    re.IGNORECASE,
)
# Internal reasoning patterns leaking as an answer
# (Devil's Advocate, validation phases, agent meta-reasoning)
_INTERNAL_REASONING_PATTERNS = re.compile(
    r"(?:"
    r"FASE_DE_REFUTA[ÇC][ÃA]O"
    r"|FASE_DE_VALIDA[ÇC][ÃA]O"
    r"|CONTRAEXEMPLO"
    r"|ANÁLISE\s+CONTRADITÓRIA"
    r"|PROTOCOLO\s+DE\s+ANÁLISE"
    r"|busca de contraexemplos"
    r"|GROUND\s*TRUTH\s+CHECK"
    r"|ACTOR.?CRITIC"
    r"|a busca de contraexemplos"
    r"|NÃO encontrou evidências que contradigam"
    r")",
    re.IGNORECASE,
)


def _is_garbage_text(text: str) -> bool:
    """Returns True if text looks like leaked tool calls, thinking, or is too short to be a real answer."""
    if not text:
        return True

    # Ignore entire <think> blocks before analysis
    clean_text = re.sub(
        r"<think>.*?(?:</think>|$)", "", text, flags=re.IGNORECASE | re.DOTALL
    ).strip()

    if len(clean_text) < 15:
        return True

    # Tool call as text: [pathrag_search(...)] or [submit_answer(...)]
    if _TOOL_CALL_PATTERN.search(clean_text):
        return True

    # Texts that begin purely with intentions ("Vou", "Necessito", etc.)
    if _THINKING_PATTERN.match(clean_text):
        return True

    # Internal Agent Reasoning (Devil's Advocate, validation phases)
    # leaking as an answer — detects at the beginning of the text (~200 chars)
    if _INTERNAL_REASONING_PATTERNS.search(clean_text[:300]):
        return True

    # Heuristic: if the clean text ends explicitly stating that it will search/check something
    # (common when the LLM forgets the tool call and writes intention as plain text)
    return bool(
        re.search(
            r"(?:vou verificar|vou realizar|vou buscar|preciso confirmar|procurar por|aguardo o retorno|farei uma busca)\b[^.!?]*$",
            clean_text,
            re.IGNORECASE,
        )
    )


# Patterns that mark the beginning of the "real answer" within mixed text
# (reasoning + response). Strip captures everything from the marker.
_ANSWER_SECTION_MARKERS = re.compile(
    r"(?:^|\n)\s*(?:"
    r"\*{0,2}Resposta\s+Final\s*[:：]\*{0,2}"  # noqa: RUF001 - matches fullwidth colon in LLM output
    r"|\*{0,2}Resposta\s*[:：]\*{0,2}"  # noqa: RUF001 - matches fullwidth colon in LLM output
    r"|\*{0,2}CONCLUSÃO\s*[:：]\*{0,2}"  # noqa: RUF001 - matches fullwidth colon in LLM output
    r"|\*{0,2}RESULTADO\s*[:：]\*{0,2}"  # noqa: RUF001 - matches fullwidth colon in LLM output
    r"|\*{0,2}RESUMO\s+FINAL\s*[:：]\*{0,2}"  # noqa: RUF001 - matches fullwidth colon in LLM output
    r")\s*\n",
    re.IGNORECASE | re.MULTILINE,
)


def _strip_reasoning_preamble(text: str) -> str:
    """Removes internal agent reasoning when mixed with real response.

    Small models (4B) often write Devil's Advocate reasoning
    as direct text followed by "Resposta Final:" with the answer.
    This function detects this pattern and extracts only the useful part.

    If no answer section marker is found, check whether the text
    starts with internal reasoning patterns and, if so, return an empty string
    so recovery_handler falls back to the RAG Fallback.

    Returns the clean text (can be empty string if everything was reasoning).
    """
    if not text:
        return text

    # Try finding response section marker
    m = _ANSWER_SECTION_MARKERS.search(text)
    if m:
        answer_part = text[m.end() :].strip()
        # Sanity check: the part extracted must be substantial
        if len(answer_part) > 30:
            return answer_part

    # If the whole text starts with internal reasoning, it returns empty
    if _INTERNAL_REASONING_PATTERNS.search(text[:300]):
        return ""

    return text


def _extract_retry_delay_seconds(err_text: str) -> float | None:
    """Extract retry delay hints from provider error payloads.

    Supports Google-style fields like "retryDelay" / "quotaResetDelay" and
    human-readable text like "quota will reset after 3s".
    """

    if not err_text:
        return None

    delays = []

    for match in _RETRY_DELAY_FIELD_RE.finditer(err_text):
        try:
            value = float(match.group(1))
            if value > 0:
                delays.append(value)
        except Exception:
            continue

    for match in _RETRY_DELAY_TEXT_RE.finditer(err_text):
        try:
            value = float(match.group(1))
            if value > 0:
                delays.append(value)
        except Exception:
            continue

    if not delays:
        return None

    # Use the largest hint and cap to avoid excessive stalls.
    return min(max(delays), 30.0)


# ── LLM Output Sanitization (Boundary Normalization) ──
# Claude Code pattern: validate/sanitize once at the boundary, not inside each tool.
# LLMs (Gemma, Llama) sometimes emit special tokens (<|"| <|im_start|> etc.)
# inside structured args like document_ids and tools_allowed, corrupting
# downstream prefetch and tool schema resolution.
_SPECIAL_TOKEN_RE = re.compile(r"<\|[^<]*?\|>?")


def _sanitize_llm_value(val: str) -> str:
    """Strip LLM special tokens and surrounding quotes from a single string value."""
    cleaned = _SPECIAL_TOKEN_RE.sub("", val).strip().strip('"').strip("'")
    return cleaned


def _sanitize_structured_args(args: dict) -> dict:
    """Sanitize structured args from LLM output.

    Only targets array-type fields that serve as identifiers (document_ids,
    tools_allowed) — never touches free-text fields like 'prompt' or 'query'
    to avoid corrupting legitimate content.
    """
    sanitizable_array_keys = {"document_ids", "tools_allowed"}
    for key in sanitizable_array_keys:
        if key in args and isinstance(args[key], list):
            cleaned = [_sanitize_llm_value(str(v)) for v in args[key]]
            cleaned = [v for v in cleaned if v]  # Drop empties
            if cleaned != args[key]:
                agent_logger.warning(f"[Sanitize] {key} limpos: {args[key]} → {cleaned}")
                args[key] = cleaned
    return args


# ── Canonical Document ID Extraction (Boundary Normalization) ──
# Claude Code pattern: single source of truth for ID extraction.
# All tools output IDs in different formats — this normalizes them
# to a canonical form so citation validation never has false positives.
_DOC_ID_PATTERNS = [
    re.compile(r'<document\s+id="([^"]+)"'),  # XML: <document id="doc-2422">
    re.compile(r"\[id_doc:\s*([^|\]]+)\]"),  # Inline: [id_doc:2422]
    re.compile(r"-\s*ID:\s*([^\s|]+)"),  # Table rows: - ID: doc-2422 |
]


def _extract_document_ids(text: str) -> set:
    """Extract and normalize document IDs from any tool result format.

    Returns a set of canonical numeric IDs (e.g. {'2422', '2423'}).
    Handles the doc-XXXX prefix transparently — both 'doc-2422' and '2422'
    normalize to '2422' so LLM citations always match.

    All patterns match structured references only (XML tags, inline citations,
    table rows), so false positives from free text are impossible.
    """
    raw_ids = set()
    for pattern in _DOC_ID_PATTERNS:
        raw_ids.update(pattern.findall(text))

    normalized = set()
    for fid in raw_ids:
        fid = fid.strip()
        if not fid:
            continue
        # Normalize: strip common prefixes (doc-, chunk-, etc.)
        has_prefix = bool(re.match(r"^(?:doc|chunk)-", fid))
        canonical = re.sub(r"^(?:doc|chunk)-", "", fid) if has_prefix else fid
        normalized.add(canonical)
        # Also add the prefixed form for bidirectional matching
        if has_prefix:
            normalized.add(fid)
    return normalized


def _extract_inline_citation_tokens(text: str) -> list[str]:
    if not text:
        return []
    return re.findall(r"\[(?:id_doc:)?([^|\]]+)", text)


def _extract_inline_evidence_tokens(text: str) -> list[str]:
    if not text:
        return []
    return re.findall(r"\[(E[^|\]]+)", text)


def _summarize_submit_payload(t_args: dict) -> dict:
    answer = t_args.get("final_answer", t_args.get("answer", ""))
    return {
        "confidence": t_args.get("confidence_score", t_args.get("confidence")),
        "answer_len": len(answer or ""),
        "answer_preview": (answer or "")[:500],
        "inline_evidence_ids": _extract_inline_evidence_tokens(answer or ""),
        "inline_doc_ids": _extract_inline_citation_tokens(answer or ""),
        "citations_payload": t_args.get("citations", []),
    }


def _resolve_evidence_ids(text: str, registry) -> str:
    """Convert [E0], [E0|ln:45] to [id_doc:X|pag:Y|ln:Z] using SourceRegistry.

    High Precision Hybrid:
    1. LLM chooses the line (semantic) → [E0
    2. Backend resolves ID + page (deterministic) → [id_doc:X
    3. Security Clipping: Validate if the LLM line falls inside the actual chunk
       - If yes: accepts LLM line (surgical accuracy)
       - If not: fallback for chunk lines (start_line-end_line)
    """
    if not registry or "[E" not in text:
        if "[E" in text:
            log_citation_event(
                "resolve_evidence_ids_skipped",
                has_registry=bool(registry),
                text_preview=text,
            )
        return text

    raw_matches = re.findall(r"\[E(\d+)((?:\|[^\]]+)?)\]", text)
    log_citation_event(
        "resolve_evidence_ids_start",
        tag_count=len(raw_matches),
        unique_evidence_ids=sorted({m[0] for m in raw_matches}),
        registry_size=len(registry),
        registry=summarize_registry(registry, limit=20),
        text_preview=text,
    )

    def _replace(m):
        try:
            eid = int(m.group(1))
        except (ValueError, TypeError):
            return m.group(0)

        llm_line_suffix = m.group(2) or ""  # .ln:45 or .ln:45-48 or empty

        record = registry.get(eid)
        resolution_mode = "evidence_id"
        if not record:
            # Fallback to absolute doc_id lookup (because orchestrator outputs the literal ID)
            record = registry.get_by_doc_id(str(eid))
            resolution_mode = "doc_id_fallback"

        if not record:
            log_citation_event(
                "resolve_evidence_id_miss",
                original_tag=m.group(0),
                evidence_id=eid,
                llm_line_suffix=llm_line_suffix,
                resolution_mode=resolution_mode,
            )
            return m.group(0)  # E# not found → CiteFix will clean later

        # --- Backend guarantees ID + Page with 100% certainty ---
        parts = [f"id_doc:{_safe_citation_id(record.document_id)}"]
        if record.page is not None:
            parts.append(f"pag:{record.page}")

        # --- Math Clipping: LLM → exact line OR fallback chunk ---
        has_valid_llm_line = False
        line_resolution = "no_line_from_llm"

        if "|ln:" in llm_line_suffix:
            try:
                ln_raw = llm_line_suffix.split("|ln:")[1]
                llm_span = 0
                if "-" in ln_raw:
                    start_str, end_str = ln_raw.split("-", 1)
                    llm_start = int(re.search(r"\d+", start_str).group())
                    llm_end = int(re.search(r"\d+", end_str).group())
                    llm_span = max(0, llm_end - llm_start)
                else:
                    llm_start = int(re.search(r"\d+", ln_raw).group())
                    llm_end = llm_start

                if llm_span > 10:
                    # Reject huge ranges ALUCINATED or explicitly provided (even without Chunk boundaries)
                    has_valid_llm_line = False
                    line_resolution = "llm_line_skipped_too_wide"
                elif record.start_line is not None and record.end_line is not None:
                    # Is the LLM line inside the actual chunk? (+2 margin overlap)
                    if record.start_line <= llm_start <= record.end_line + 2:
                        parts.append(llm_line_suffix.lstrip("|"))
                        has_valid_llm_line = True
                        line_resolution = "llm_line_accepted"
                    elif (
                        llm_start < record.start_line
                        and llm_start >= 1
                        and llm_end <= min(max(1, record.end_line - record.start_line + 1), 20)
                    ):
                        # Some models cite the line relative to the snippet displayed
                        # instead of the absolute document line. Convert to
                        # avoid falling into whole chunk reference.
                        abs_start = record.start_line + llm_start - 1
                        abs_end = record.start_line + llm_end - 1
                        if abs_end != abs_start:
                            parts.append(f"ln:{abs_start}-{abs_end}")
                        else:
                            parts.append(f"ln:{abs_start}")
                        has_valid_llm_line = True
                        line_resolution = "llm_line_relative_converted"
                    else:
                        has_valid_llm_line = False
                        line_resolution = "llm_line_out_of_bounds"
                else:
                    # No bouquets to validate And small span → rely on the LLM line
                    parts.append(llm_line_suffix.lstrip("|"))
                    has_valid_llm_line = True
                    line_resolution = "llm_line_unchecked"
            except Exception:
                line_resolution = "llm_line_parse_error"
                pass  # Parse falhou → fallback

        # Deterministic Fallback: LLM has forgotten or hallucinated outside the limits
        # IMPORTANT: Only inject chunk lines for SMALL chunks (≤10 lines).
        # For large chunks (like the 18-line ln:26-44 example), injecting the
        # entire range makes the frontend highlight too much text, confusing
        # the user. Better to show page-only reference for large chunks.
        if not has_valid_llm_line and record.start_line is not None:
            chunk_span = (record.end_line or record.start_line) - record.start_line
            if chunk_span <= 6:
                # Small chunk — safe to reference the whole thing
                if record.end_line and record.end_line != record.start_line:
                    parts.append(f"ln:{record.start_line}-{record.end_line}")
                else:
                    parts.append(f"ln:{record.start_line}")
                line_resolution = "chunk_bounds_fallback_small"
            else:
                # Large chunk — don't inject misleading line range
                line_resolution = "chunk_bounds_skipped_too_wide"

        resolved = "[" + "|".join(parts) + "]"
        log_citation_event(
            "resolve_evidence_id_hit",
            original_tag=m.group(0),
            resolved_tag=resolved,
            evidence_id=eid,
            llm_line_suffix=llm_line_suffix,
            resolution_mode=resolution_mode,
            line_resolution=line_resolution,
            record={
                "evidence_id": record.evidence_id,
                "document_id": record.document_id,
                "full_doc_id": record.full_doc_id,
                "chunk_id": record.chunk_id,
                "filename": record.filename,
                "page": record.page,
                "start_line": record.start_line,
                "end_line": record.end_line,
                "retriever": record.retriever,
            },
        )
        return resolved

    # Captura [E0], [E0|ln:45], [E0|ln:45-48]
    resolved_text = re.sub(r"\[E(\d+)((?:\|[^\]]+)?)\]", _replace, text)
    log_citation_event(
        "resolve_evidence_ids_complete",
        before_preview=text,
        after_preview=resolved_text,
        resolved_doc_ids=_extract_inline_citation_tokens(resolved_text),
    )
    return resolved_text


def _extract_answer_from_leaked_text(raw_text: str) -> dict | None:
    """
    Parse text from Gemini that contains simulated tool calls instead of using the actual API.
    Detects multiple leak patterns:
      1. [func_name:submit_answer, parameters={...}]
      2. func_name:Resposta Final, parameters={...}
      3. submit_answer\n{...} (bare tool name + JSON)
      4. JSON block with "answer" field loose in text
      5. submit_answer( answer="...", citations=[], confidence=0.8 ) (Python function-call style)
    Returns dict with {answer, citations, confidence} or None if no leak was detected.
    """
    import json as _json

    # Pattern 1 & 2: [func_name:...] or func_name:..., parameters={...}
    m = re.search(
        r"(?:\[func_name:|func_name:)[^,]*,\s*parameters\s*=\s*(\{.*\})",
        raw_text,
        re.DOTALL,
    )
    if m:
        try:
            j = _json.loads(m.group(1).rstrip("]"))
            if j.get("answer") and len(j["answer"]) > 10:
                return {
                    "answer": j["answer"].strip(),
                    "citations": j.get("citations", []),
                    "confidence": j.get("confidence", 0.5),
                }
        except Exception:
            pass

    # Pattern 3: submit_answer\n{...} (tool name + JSON block)
    m2 = re.search(r"submit_answer\s*\n\s*(\{.*\})", raw_text, re.DOTALL)
    if m2:
        try:
            j2 = _json.loads(m2.group(1))
            if j2.get("answer") and len(j2["answer"]) > 10:
                return {
                    "answer": j2["answer"].strip(),
                    "citations": j2.get("citations", []),
                    "confidence": j2.get("confidence", 0.5),
                }
        except Exception:
            pass

    # Pattern 4: JSON loose with "answer" key in text
    m3 = re.search(r'(\{\s*"answer"\s*:\s*".*?\})\s*$', raw_text, re.DOTALL)
    if m3:
        try:
            j3 = _json.loads(m3.group(1))
            if j3.get("answer") and len(j3["answer"]) > 10:
                return {
                    "answer": j3["answer"].strip(),
                    "citations": j3.get("citations", []),
                    "confidence": j3.get("confidence", 0.5),
                }
        except Exception:
            pass

    # Pattern 5: submit_answer(answer="...", quotes=[...], confidence=0.8 )
    # Python function-call style — Gemini sometimes emits this format.
    # Instead of fragile balanced-paren matching (which breaks when answer text
    # contains parenthesized aliases), extract kwargs directly
    # via regex from the text after "submit_answer(".
    m5 = re.search(r"submit_answer\s*\(", raw_text)
    if m5:
        remainder = raw_text[m5.end() :]

        # Extract answer= value (handles escaped quotes inside)
        ans_m = re.search(r'answer\s*=\s*"((?:[^"\\]|\\.)*)"', remainder, re.DOTALL)
        if not ans_m:
            ans_m = re.search(r"answer\s*=\s*'((?:[^'\\]|\\.)*)'", remainder, re.DOTALL)

        if ans_m and len(ans_m.group(1)) > 10:
            answer_val = ans_m.group(1).replace('\\"', '"').replace("\\'", "'").strip()

            # Extract confidence
            conf_m = re.search(r"confidence\s*=\s*([\d.]+)", remainder)
            confidence = float(conf_m.group(1)) if conf_m else 0.5

            # Extract citations (try to parse the list)
            citations = []
            cit_m = re.search(r"citations\s*=\s*(\[.*?\])", remainder, re.DOTALL)
            if cit_m:
                with contextlib.suppress(Exception):
                    citations = _json.loads(cit_m.group(1))

            return {
                "answer": answer_val,
                "citations": citations,
                "confidence": confidence,
            }

    # Default 6:``json [{"name": "submit_answer", "parameters": {...}}] ```
    # Llama/Scout often wraps tool calls in markdown code blocks as JSON arrays.
    m6 = re.search(r"```(?:json)?\s*\[\s*\{", raw_text, re.DOTALL)
    if m6:
        # Extract the JSON array from the code block
        block_end = raw_text.find("```", m6.end())
        if block_end == -1:
            block_end = len(raw_text)
        json_block = raw_text[m6.end() - 1 : block_end].strip()
        # Find outermost array
        arr_match = re.search(r"(\[\s*\{.*\}\s*\])", json_block, re.DOTALL)
        if arr_match:
            try:
                arr = _json.loads(arr_match.group(1))
                if isinstance(arr, list):
                    for item in arr:
                        params = item.get("parameters", item)
                        if params.get("answer") and len(params["answer"]) > 10:
                            return {
                                "answer": params["answer"].strip(),
                                "citations": params.get("citations", []),
                                "confidence": params.get("confidence", 0.5),
                            }
            except Exception:
                pass

    # Pattern 7: Conversational Leak (Long text containing RAG citations)
    # Small models often spit out the response in run text instead of using tool syntax.
    if (
        re.search(r"\[E\d+(?:\|[^\]]+)?\]", raw_text)
        and not re.search(r"<think>|\[think\]", raw_text, re.IGNORECASE)
        and len(raw_text.strip()) > 15
    ):
        return {
            "answer": raw_text.strip(),
            "citations": [],
            "confidence": 0.8,
        }

    return None


def _protect_tool_invariants(messages: list[dict], max_chars: int = 90000) -> list[dict]:
    """
    Prevents dangerous truncation that cuts parts of the tool cycle.
    Avoids the error "400 Bad Request: orphan tool_result".
    """
    total_chars = sum(len(str(m)) for m in messages)
    if total_chars <= max_chars:
        return messages

    system_prompt = messages[0]
    current_chars = 0
    start_index = len(messages) - 1

    for i in range(len(messages) - 1, 0, -1):
        msg_chars = len(str(messages[i]))
        if current_chars + msg_chars > max_chars:
            start_index = i + 1
            break
        current_chars += msg_chars
        start_index = i

    # Thermal protection (Root Cause: IndexError fix):
    # If the last item on the list alone is larger than max_chars,
    # start_index would point out the array (len(messages)).
    # We bring it back to the last inevitable item.
    if start_index >= len(messages):
        start_index = len(messages) - 1

    while start_index > 1:
        is_safe = True

        # 1. You can't start with a tool_result
        if messages[start_index].get("role") == "tool":
            is_safe = False

        # 2. The message PREVIOUS to the cut cannot be an assistant with tool_calls
        prev_msg = messages[start_index - 1]
        if prev_msg.get("role") == "assistant" and prev_msg.get("tool_calls"):
            is_safe = False

        if is_safe:
            break

        start_index -= 1

    if start_index > 1:
        agent_logger.info(
            f"Context protection activated: History cut at index {start_index} to avoid token overflow ({current_chars} chars projected), keeping tool calls intact."
        )
        return [
            system_prompt,
            {
                "role": "user",
                "content": "[SYSTEM NOTICE: Previous interactions omitted due to memory limit. Your discovered facts are preserved in the system prompt Scratchpad above. Continue your investigation from here.]",
            },
            *messages[start_index:],
        ]

    return messages


# --- UNIFIED MICROCOMPACT V2 (Nanobot/Hermes pattern) ---
_COMPACTABLE_TOOLS = frozenset(
    {
        "pathrag_search",  # XML chunk results - largest consumer, vital to compact old ones
        "rag_search",  # Hybrid/Vector results
        "keyword_search",  # Textual matches — already absorbed
        "exact_search",  # Exact Search — already absorbed
        "grep_search_db",  # Regex matches — already absorbed
        "list_documents",  # Structural listing — disposable
        "inspect_document",  # Headings/navigation — disposable
        "read_chunk_detail",  # Targeted reading — disposable
        "read_document",  # Full reading — large but re-readable
        "sql_query",  # Numerical results — already processed
        "manage_todos",  # Task Status — Disposable
        "web_fetch",  # Web content — disposable
        "locate_section",  # Section Location — Disposable
        "search_worker",  # Extraction Search — Disposable
    }
)
# Microcompact v2: constants (Nanobot pattern)
_MICROCOMPACT_KEEP_RECENT = 6  # Number of recent tool results kept intact
_MICROCOMPACT_MIN_CHARS = 300  # Only compact if content > N chars


def _extract_tool_meta(tool_name: str, content: str) -> str:
    """Extracts meta-information from the result of a tool for the rich placeholder.

    Instead of generic "[Output removed]", it generates an information one-liner:
    "query='searched term', 3 documents returned, 8,500 chars"

    This allows the model to know WHAT has already been searched without rereading the content,
    preventing duplicate searches (Hermes Structured Compaction pattern).
    """
    chars = len(content)

    if tool_name in ("rag_search", "pathrag_search", "keyword_search", "exact_search"):
        # Extract query from content (XML or JSON format)
        q_match = re.search(r'query["\s:=]+["\']?([^"\'<\n]{3,80})', content[:500])
        query_info = f"query='{q_match.group(1).strip()[:60]}'" if q_match else ""
        # Count returned documents
        doc_count = len(re.findall(r"<document\s+id=", content))
        # Enriched placeholder: extract doc IDs so LLM knows what was already retrieved
        doc_ids = re.findall(r'<document\s+id=["\']?(\w+)', content)
        if not doc_ids:
            doc_ids = re.findall(r"\[E(\d+)\]", content)
        id_suffix = f" (IDs: {', '.join(doc_ids[:8])})" if doc_ids else ""
        if doc_count:
            return f"{query_info}, {doc_count} documents returned{id_suffix}, {chars:,} chars"
        # Count generic matches
        match_count = content.count("\n") + 1
        return f"{query_info}, ~{match_count} results, {chars:,} chars"

    elif tool_name == "read_document":
        doc_id_match = re.search(r'(?:document_id|id)["\s:=]+["\']?(\w+)', content[:200])
        doc_id = doc_id_match.group(1) if doc_id_match else "?"
        return f"doc_id={doc_id}, {chars:,} chars read"

    elif tool_name == "read_chunk_detail":
        chunk_match = re.search(r'chunk[_\s]?id["\s:=]+["\']?(\w+)', content[:200])
        if chunk_match:
            chunk_id = chunk_match.group(1)
        else:
            doc_match = re.search(r'<document\s+id=["\']?([^"\'\s>]+)', content[:400])
            if not doc_match:
                doc_match = re.search(
                    r'(?:doc(?:ument)?_?id)["\s:=]+["\']?([\w\-:]+)', content[:300], re.IGNORECASE
                )
            chunk_id = doc_match.group(1) if doc_match else "?"
        return f"chunk_id={chunk_id}, {chars:,} chars"

    elif tool_name == "grep_search_db":
        pattern_match = re.search(r'(?:regex|pattern)["\s:=]+["\']?(.{3,40})', content[:300])
        pattern = pattern_match.group(1).strip("\"'") if pattern_match else ""
        match_count = content.count("\n")
        return f"pattern='{pattern[:30]}', ~{match_count} lines, {chars:,} chars"

    elif tool_name == "sql_query":
        sql_match = re.search(r"(?:SELECT|INSERT|UPDATE)\s+.{5,60}", content[:300], re.IGNORECASE)
        sql_preview = sql_match.group(0)[:50] if sql_match else ""
        return f"sql='{sql_preview}', {chars:,} chars"

    elif tool_name == "list_documents":
        doc_count = content.count("id_doc:") + content.count('"id"')
        return f"{doc_count} documents listed, {chars:,} chars"

    elif tool_name in ("inspect_document", "locate_section"):
        return f"navigation/headings, {chars:,} chars"

    # Generic Fallback
    return f"{chars:,} chars"


def _microcompact(messages: list[dict]) -> list[dict]:
    """Nanobot-style microcompact: replaces old tool results with rich one-liners.

    Algorithm:
    1. Identifies all role="tool" messages with name in _COMPACTABLE_TOOLS
    2. Keep the latest _MICROCOMPACT_KEEP_RECENT intact
    3. Replace the old with placeholder with preserved meta-information

    Characteristics:
    - DO NOT use LLM — it is pure string manipulation, O(n) and zero cost
    - DOES NOT mutate the original messages — creates a lazy copy (only if there is something to compact)
    - Preserves tool_call_id and name (avoids orphan tool_result errors)
    - RICH placeholder: "[pathrag_search: Query='X', 3 docs, 8500 chars — omitted]"
      instead of the generic "[Output removed]", preventing duplicate searches
    """
    # Collects contents of all compactable tools
    compactable_indices: list[int] = []
    for idx, msg in enumerate(messages):
        if (
            isinstance(msg, dict)
            and msg.get("role") == "tool"
            and msg.get("name") in _COMPACTABLE_TOOLS
        ):
            compactable_indices.append(idx)

    # If we have less than the threshold, there's nothing to compact
    if len(compactable_indices) <= _MICROCOMPACT_KEEP_RECENT:
        return messages

    # Ancient Indices = all except the latest N
    stale_indices = compactable_indices[: len(compactable_indices) - _MICROCOMPACT_KEEP_RECENT]

    # Lazy copy: only create new list if you need to mutate
    updated: list[dict] | None = None
    compacted_count = 0
    tokens_freed = 0

    for idx in stale_indices:
        msg = messages[idx]
        content = msg.get("content", "")
        if not isinstance(content, str) or len(content) < _MICROCOMPACT_MIN_CHARS:
            continue
        # Already compacted?
        if content.startswith("[") and "omitted" in content[:80]:
            continue

        tool_name = msg.get("name", "tool")
        meta = _extract_tool_meta(tool_name, content)
        placeholder = f"[{tool_name}: {meta} — result omitted from context]"

        if updated is None:
            updated = [dict(m) for m in messages]

        tokens_freed += len(content) // 4
        updated[idx] = {
            "role": "tool",
            "tool_call_id": msg.get("tool_call_id", ""),
            "name": tool_name,
            "content": placeholder,
        }
        compacted_count += 1

    if compacted_count > 0:
        agent_logger.info(
            f"[MicroCompact v2] {compacted_count} tool results compacted with rich placeholders. "
            f"~{tokens_freed:,} tokens freed. "
            f"{len(compactable_indices) - len(stale_indices)} recent results preserved intact."
        )

    return updated if updated is not None else messages


def _prune_old_tool_outputs(
    messages: list[dict], max_tool_tokens: int = 30000, preserve_tail: int = 6
) -> list[dict]:
    """DEPRECATED: Use _microcompact() for turn-based compaction (Nanobot pattern).

    Maintained as fallback for emergency overflow guard (token budget based).
    Called only when _microcompact was not enough and context
    still exceeds the usable limit (>= _usable_tokens).
    """
    if len(messages) <= preserve_tail + 2:
        return messages

    tail_boundary = len(messages) - preserve_tail
    tool_token_total = 0
    tool_indices = []

    for i in range(1, tail_boundary):
        msg = messages[i]
        if not isinstance(msg, dict) or msg.get("role") != "tool":
            continue
        tool_name = msg.get("name", "")
        if tool_name not in _COMPACTABLE_TOOLS:
            continue
        content = str(msg.get("content", ""))
        # Skip already compressed by _microcompact
        if content.startswith("[") and "omitted" in content[:80]:
            continue
        est_tokens = len(content) // 4
        tool_indices.append((i, est_tokens, tool_name))
        tool_token_total += est_tokens

    if tool_token_total <= max_tool_tokens:
        return messages

    tokens_to_prune = tool_token_total - max_tool_tokens
    pruned_count = 0

    for idx, est_tokens, tool_name in tool_indices:
        if tokens_to_prune <= 0:
            break
        content = str(messages[idx].get("content", ""))
        meta = _extract_tool_meta(tool_name, content)
        messages[idx] = {
            "role": "tool",
            "tool_call_id": messages[idx].get("tool_call_id", ""),
            "name": tool_name,
            "content": f"[Output pruned] [{tool_name}: {meta} — result omitted (overflow guard)]",
        }
        tokens_to_prune -= est_tokens
        pruned_count += 1

    if pruned_count > 0:
        agent_logger.info(
            f"[OverflowGuard] {pruned_count} tool outputs pruned by token budget. "
            f"Tokens freed: ~{tool_token_total - max_tool_tokens:,}."
        )

    return messages

import hashlib
import json
import logging
import re
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from pathyderm.generation.citations.source_registry import SourceRegistry

agent_logger = logging.getLogger("PathRAG_Agent")


class SessionMemory:
    """
    Self-Healing Memory (SHM)
    Implementation inspired by claude code for RAG agents in long sessions.

    Layers:
    - L1 (MicroCompact): Truncates large payloads and deduplicates tool results already read in the same session.
    - L2 (Scratchpad): An updated dictionary every N iterations using LLM, focusing
                     in what we know (facts), current state and errors.
    - L3 (Ground Truth): Before submitting an answer, the agent validates facts based on Chunks.
    """

    def __init__(self, thread_uuid: str):
        self.thread_uuid = thread_uuid
        self.scratchpad = {
            "current_state": "Initializing RAG agent.",
            "discovered_facts": [],
            "files_read": {},  # file/chunk hash -> bool (For File Read Dedup L1)
            "errors_corrections": [],
            "valid_document_ids": [],
        }
        self.tool_history: list[dict[str, Any]] = []
        self._iteration_count = 0
        # TodoWrite: Task Tracker inspired by Claude Code
        self.todos: list[dict[str, str]] = []
        self.turns_since_todo_write: int = 0
        # Query dedup: Track already executed searches
        self.search_queries: list[tuple[str, str]] = []
        # SourceRegistry: SOTA Evidence Pack (Dify + RAGFlow pattern)
        # Canonical source-of-truth for document tracking. Replaces
        # the informal dict-based retrieved_context_data over time.
        from pathyderm.generation.citations.source_registry import SourceRegistry

        self.source_registry = SourceRegistry()

    def is_duplicate_search(self, tool: str, query: str, threshold: float = 0.80) -> bool:
        """Detect whether semantically equivalent search has already been executed."""
        if tool not in (
            "search_worker",
            "pathrag_search",
            "exact_search",
            "keyword_search",
            "grep_search_db",
        ):
            return False
        import unicodedata

        def _normalize(text: str) -> set:
            # NFKD Standardization to remove accents, lowercase and tokenization
            if not text:
                return set()
            clean = (
                unicodedata.normalize("NFKD", text)
                .encode("ASCII", "ignore")
                .decode("utf-8")
                .lower()
            )
            return set(clean.split())

        current_words = _normalize(query)
        if not current_words:
            return False
        for past_tool, past in self.search_queries[-10:]:
            if past_tool != tool:
                continue
            past_words = _normalize(past)
            if not past_words:
                continue
            overlap = len(current_words & past_words) / len(current_words | past_words)
            if overlap >= threshold:
                return True
        return False

    def record_search(self, tool: str, query: str):
        """Register executed search for future deduplication."""
        self.search_queries.append((tool, query))

    # =========================================================================
    # L1: MicroCompact
    # =========================================================================
    # Tool limits (chars) — Claude Code maxResultSizeChars + agent MAX_BYTES
    _TOOL_MAX_CHARS: ClassVar[dict] = {
        "keyword_search": 3000,  # Textual results — preview is enough
        "grep_search_db": 2500,  # Regex matches — targeted
        "inspect_document": 1200,  # Headings/TOC — very compact
        "list_documents": 3000,  # Doc listing
        "exact_search": 3000,  # Exact Search
        "locate_section": 2000,  # Section Location
        "sql_query": 3000,  # SQL query results
        "manage_todos": 1500,  # Task tracker
        "web_fetch": 8000,  # Web content — larger
        "pathrag_search": 32000,  # XML documents — preserve more (Evidence Pack)
        "read_document": 32000,  # Full read — high threshold
        "read_chunk_detail": 8000,  # Single chunk
        "search_worker": 5000,  # Search with extraction
    }
    _DEFAULT_MAX_CHARS = 12000

    # Delegation Hints per tool type (tool-output truncation pattern)
    _TRUNCATION_HINTS: ClassVar[dict] = {
        "keyword_search": "Refine the search with more specific terms or use 'spawn_worker' for detailed analysis.",
        "grep_search_db": "Refine the regex or use 'spawn_worker' for detailed content analysis.",
        "inspect_document": "Use 'read_document' with offset_chars to read specific sections.",
        "pathrag_search": "Run targeted searches to retrieve specific documents.",
        "read_document": "Use 'read_document' with offset_chars to read the rest of the document.",
        "read_chunk_detail": "The most relevant data was preserved above.",
        "exact_search": "Refine the exact search with more specific terms.",
        "list_documents": "Use 'inspect_document' on the most relevant documents.",
        "sql_query": "Refine the SQL query to return fewer results.",
    }
    _DEFAULT_HINT = "Use more specific search tools to refine."

    def micro_compact(self, tool_name: str, tool_result: Any, max_tokens: int = 8000) -> str:
        """
        Apply compression techniques at a tool result level before sending
        to the LLM (microCompact.ts + tool-output truncation).
        - Per-tool character limits (Claude Code maxResultSizeChars pattern)
        - Delegation hints per tool type (tool-output truncation pattern)
        - Prevents 'context overflow' by cutting giant arrays
        - Replaces Chunks returns that have already been read entirely by stub
        """
        try:
            # Serialize
            if isinstance(tool_result, str):
                result_str = tool_result
            else:
                result_str = json.dumps(tool_result, ensure_ascii=False)

            # File Read Dedup: If it is a literal file read or doc
            if tool_name in ["read_document", "read_chunk_detail"]:
                content_hash = hashlib.md5(result_str.encode()).hexdigest()
                if content_hash in self.scratchpad["files_read"]:
                    return "[Identical content already analyzed earlier — omitted to save tokens]"
                self.scratchpad["files_read"][content_hash] = True

            # Per-tool threshold (Claude Code maxResultSizeChars pattern)
            max_chars = self._TOOL_MAX_CHARS.get(tool_name, self._DEFAULT_MAX_CHARS)
            if self.scratchpad.get("small_model_mode"):
                if tool_name == "pathrag_search":
                    max_chars = min(max_chars, 12000)
                elif tool_name == "read_document":
                    max_chars = min(max_chars, 10000)
            # Respects caller override if provided (backward compat)
            if max_tokens != 8000:
                max_chars = max_tokens * 4

            if len(result_str) > max_chars:
                agent_logger.debug(
                    f"[SHM L1] Truncating result of {tool_name} ({len(result_str)} chars → {max_chars} chars limit)"
                )

                # Delegation hint for this tool type (tool-output truncation pattern)
                _hint = self._TRUNCATION_HINTS.get(tool_name, self._DEFAULT_HINT)

                # P0 Fix #4: For XML sources, preserve top-N entire documents instead of blindly cutting in the middle
                if tool_name == "pathrag_search":
                    import re as _re

                    doc_pattern = _re.compile(
                        r'<document\s+id="([^"]+)">.*?</document>', _re.DOTALL
                    )
                    all_docs = list(doc_pattern.finditer(result_str))

                    if all_docs:
                        # Preserves the first N documents (which are the most relevant by ranking)
                        kept_chars = 0
                        kept_count = 0
                        truncation_point = 0
                        for match in all_docs:
                            doc_end = match.end()
                            if kept_chars + (doc_end - match.start()) > max_chars:
                                break
                            truncation_point = doc_end
                            kept_chars += doc_end - match.start()
                            kept_count += 1

                        if truncation_point > 0 and kept_count > 0:
                            total_docs = len(all_docs)
                            omitted = total_docs - kept_count
                            result_str = (
                                result_str[:truncation_point]
                                + f"\n\n[... {omitted} documents omitted (positions {kept_count + 1}-{total_docs}). {_hint} ...]"
                            )
                        else:
                            # Fallback: If not even the first document fits, cut at the boundary
                            truncation_point = result_str.rfind("</document>", 0, max_chars)
                            if truncation_point > 0:
                                truncation_point += len("</document>")
                                result_str = (
                                    result_str[:truncation_point]
                                    + f"\n\n[... document truncated. {_hint} ...]"
                                )
                            else:
                                result_str = (
                                    result_str[:max_chars]
                                    + f"\n\n[... {len(result_str) - max_chars} chars truncated. {_hint}]"
                                )
                    else:
                        # Without structured XML documents, cut at the boundary
                        truncation_point = result_str.rfind("</document>", 0, max_chars)
                        if truncation_point > 0:
                            truncation_point += len("</document>")
                            result_str = (
                                result_str[:truncation_point]
                                + f"\n\n[... content truncated. {_hint} ...]"
                            )
                        else:
                            result_str = (
                                result_str[:max_chars]
                                + f"\n\n[... {len(result_str) - max_chars} chars truncated. {_hint}]"
                            )
                else:
                    # For other tools: XML boundary if possible, otherwise cut straight
                    truncation_point = result_str.rfind("</document>", 0, max_chars)
                    if truncation_point > 0:
                        truncation_point += len("</document>")
                        result_str = (
                            result_str[:truncation_point]
                            + f"\n\n[... content truncated. {_hint} ...]"
                        )
                    else:
                        result_str = (
                            result_str[:max_chars]
                            + f"\n\n[... {len(result_str) - max_chars} chars truncated. {_hint}]"
                        )

                return result_str

            return result_str
        except Exception as e:
            agent_logger.warning(f"Error in micro_compact ({tool_name}): {e}", exc_info=True)
            return str(tool_result)

    # =========================================================================
    # TodoWrite: Task Tracker (Claude Code Pattern)
    # =========================================================================
    def update_todos(self, new_todos: list[dict[str, str]]) -> str:
        """
        Updates the list of tasks with atomic replacement.
        Auto-cleanup: If all tasks are completed, zero the list.
        """
        if new_todos and all(t.get("status") == "completed" for t in new_todos):
            agent_logger.info("[TodoWrite] All tasks completed. List cleared (auto-cleanup).")
            self.todos = []
        else:
            self.todos = new_todos
        self.turns_since_todo_write = 0
        return "Task list updated successfully."

    def get_todos_summary(self) -> str:
        """
        Surrender the list of tasks for injection into System Prompt.
        Returns empty string if there are no active tasks.
        """
        if not self.todos:
            return ""
        icons = {"pending": "[ ]", "in_progress": "[/]", "completed": "[x]"}
        lines = [
            f"{icons.get(t.get('status', 'pending'), '[ ]')} {t.get('content', '?')}"
            for t in self.todos
        ]
        return "--- [TASK TRACKER] ---\n" + "\n".join(lines) + "\n----------------------"

    # =========================================================================
    # L2: Session Scratchpad
    # =========================================================================
    def get_scratchpad_summary(self) -> str:
        """
        Generates a compact view of L2 to inject into System Prompt or user msg.
        """
        facts = (
            "\n- ".join(self.scratchpad["discovered_facts"])
            if self.scratchpad["discovered_facts"]
            else "None yet."
        )
        errors = (
            "\n- ".join(self.scratchpad["errors_corrections"])
            if self.scratchpad["errors_corrections"]
            else "None yet."
        )

        return f"""--- [AGENT INTERNAL MEMORY] ---
* Current State: {self.scratchpad["current_state"]}
* Consolidated Facts:
- {facts}
* Errors and Corrections (Do not repeat!):
- {errors}
-----------------------------------"""

    # =========================================================================
    # L3: Ground Truth Validation
    # =========================================================================
    async def validate_ground_truth(
        self, llm_model_func: callable, chunks_context: str
    ) -> list[dict]:
        """
        L3: Validates facts discovered against the context of citations using quick model.
        Reactivated with fast (cheap) model to catch semantic contradictions without blocking TTFT.
        """
        if not self.scratchpad["discovered_facts"] or not chunks_context:
            return []

        facts = "\n".join(f"- {f}" for f in self.scratchpad["discovered_facts"][-5:])
        prompt = f"""Check whether the facts below are CONSISTENT with the provided citations.
If any fact is directly contradicted by the citations, answer ONLY with the incorrect fact.
If all are consistent, answer ONLY: OK

Discovered facts:
{facts}

Declared citations:
{chunks_context[:3000]}"""

        try:
            res = await llm_model_func(
                prompt_text=prompt,
                system_prompt="You are a fact validator. Answer ONLY 'OK' or list the incorrect facts. No explanations.",
            )
            if res and "OK" not in res.strip().upper()[:5]:
                agent_logger.warning(f"[SHM L3] Ground Truth detected inconsistency: {res[:200]}")
                self.scratchpad["errors_corrections"].append(f"L3 Warning: {res[:150]}")
                return [{"warning": res[:200]}]
        except Exception as e:
            agent_logger.warning(f"[SHM L3] Validation error (non-fatal): {e}")
        return []

    # =========================================================================
    # L4: Actor-Critic (Red Team / Devil's Advocate)
    # =========================================================================
    async def evaluate_alternative_hypotheses(
        self, llm_model_func: callable, original_query: str, proposed_answer: str
    ) -> dict:
        """
        L4: Act as Devil's Advocate. Forces the agent to consider alternatives
        before accepting the final answer, preventing confirmation bias and shallow exits.
        """
        if not proposed_answer or len(proposed_answer.strip()) < 10:
            return {"severity": 0, "doubt": "Empty answer."}

        prompt = f"""You are a Pragmatic Critical Auditor (Devil's Advocate).
Your role is to assess whether there are critical CAVEATS, EXCEPTIONS, BIASES or BLIND SPOTS in the Proposed Answer — BUT only those GROUNDED in the case context already retrieved.

Original User Question:
"{original_query}"

Answer Proposed by the main AI:
"{proposed_answer}"

ASSESS:
1. Is there any alternative interpretation EVIDENCED in the documents already retrieved that would contradict this?
2. Did the AI assume something in the text without considering exception clauses PRESENT in the consulted excerpts (e.g.: 'It is prohibited, EXCEPT if...')?
3. Is there any nuance IN THE DOCUMENTS ALREADY READ that would sharply change the decision (Critical Blind Spot)?

ABSOLUTE CALIBRATION RULE:
- DO NOT penalize for hypothetical scenarios with no basis in the documents (e.g.: "what if the company changed its name?", "what if there was a restructuring?"). Hypotheses without documentary evidence DO NOT justify severity >= 5.
- Only assign severity >= 5 if you identify a CONCRETE CONTRADICTION or EXCEPTION that already appears in the retrieved excerpts.

Based on your analysis, generate A SINGLE JSON BLOCK. DO NOT USE MARKDOWN TAGS (```json). RETURN ONLY THE JSON Dictionary:
{{
  "severity": <integer_between_1_and_10>,
  "doubt": "<short sentence prompting investigation of the blind spot. E.g.: 'You did not check whether there are exception clauses in the contract', or 'empty' if the answer is flawless>"
}}

SEVERITY GUIDE:
1-3: Obvious answer with low factual risk (e.g.: exact dates, direct terms) OR speculation with no documentary basis.
4-5: Plausible nuance with some partial evidence in the documents.
6-7: Real contradiction identified in the excerpts — concrete information was ignored.
8-10: Very serious blind spot with direct documentary proof that ruins the entire analysis.

RETURN ONLY VALID JSON."""

        try:
            res = await llm_model_func(
                prompt_text=prompt,
                system_prompt="You are a logic critic. Return STRICTLY a JSON as required.",
            )
            # Extract JSON (Llama/Gemini safe)
            json_text = res.strip()
            import re

            json_text = re.sub(r"^```(?:json)?\s*", "", json_text)
            json_text = re.sub(r"\s*```$", "", json_text)

            import json

            data = json.loads(json_text)
            severity = int(data.get("severity", 0))
            doubt = str(data.get("doubt", ""))

            agent_logger.info(
                f"[SHM L4] Actor-Critic evaluated. Severity={severity}, Doubt='{doubt[:100]}'"
            )
            return {"severity": severity, "doubt": doubt}

        except Exception as e:
            agent_logger.warning(
                f"[SHM L4] Error validating alternative hypotheses (non-fatal): {e}"
            )
            return {"severity": 0, "doubt": "Audit error."}

    # =========================================================================
    # L4b: Overlooked Evidence Check (Cross-Reference)
    # =========================================================================
    async def check_overlooked_evidence(
        self,
        llm_model_func: callable,
        original_query: str,
        proposed_answer: str,
        source_registry: "SourceRegistry | None" = None,
    ) -> dict:
        """
        L4b: Confronts the proposed response with the real content of sources
        recovered to detect key information ignored by the agent.

        Unlike the L4 (evaluate_alternative_hypotheses) that evaluates logical bias,
        this method is a factual cross-reference:
        - Extract content_preview from each source in SourceRegistry
        - Ask LLM: "Is there key information in these excerpts that the answer ignored?"
        - If it detects a serious omission (e.g. location name, date, value), it returns high severity

        Cost: 1 call LLM fast (~500 tokens input). Zero if there are no sources.
        """
        if not proposed_answer or not source_registry or len(source_registry) == 0:
            return {"severity": 0, "doubt": ""}

        # Set the source summary with content_preview
        source_snippets = []
        for record in source_registry:
            preview = record.content_preview or ""
            if len(preview) < 20:
                continue
            source_snippets.append(
                f"[E{record.evidence_id}] (file: {record.filename or 'N/A'}, page: {record.page or '?'}):\n{preview[:400]}"
            )

        if not source_snippets:
            return {"severity": 0, "doubt": ""}

        # Limits to 8 sources to not pop context
        sources_text = "\n---\n".join(source_snippets[:8])

        prompt = f"""You are a Completeness Auditor. Your ONLY task is to check whether the Proposed Answer IGNORED key information that is EXPLICITLY present in the Retrieved Excerpts.

User Question:
"{original_query}"

Answer Proposed by the AI:
"{proposed_answer[:1500]}"

Retrieved Excerpts (Evidence Pack):
{sources_text}

STRICT INSTRUCTIONS:
1. Read each retrieved excerpt and identify concrete PROPER NAMES, PLACES, DATES, AMOUNTS, POSITIONS or ENTITIES that directly answer the user's question.
2. Check whether the Answer mentions OR paraphrases this information.
3. If a key fact is in the excerpts but does NOT appear in the answer, that is a SERIOUS OMISSION.
4. DO NOT penalize for secondary information or generic procedural details.
5. Focus ONLY on information that would change the user's understanding if included.

Return STRICTLY a JSON (no markdown, no explanation):
{{
  "severity": <0-10>,
  "doubt": "<short sentence describing the ignored information, or empty if nothing relevant was omitted>",
  "overlooked_entities": ["<list of omitted names/places/facts>"]
}}

SEVERITY:
0-2: Answer covers all the key points of the excerpts.
3-5: Some relevant detail omitted (e.g.: specific date, exact position).
6-8: CENTRAL information ignored (e.g.: name of the workplace, employer).
9-10: The answer contradicts or completely ignores the most obvious evidence."""

        try:
            res = await llm_model_func(
                prompt_text=prompt,
                system_prompt="You are a factual completeness auditor. Return ONLY valid JSON.",
            )

            json_text = res.strip()
            json_text = re.sub(r"^```(?:json)?\s*", "", json_text)
            json_text = re.sub(r"\s*```$", "", json_text)

            data = json.loads(json_text)
            severity = int(data.get("severity", 0))
            doubt = str(data.get("doubt", ""))
            overlooked = data.get("overlooked_entities", [])

            agent_logger.info(
                f"[SHM L4b] Overlooked Evidence Check: severity={severity}, "
                f"doubt='{doubt[:100]}', overlooked={overlooked}"
            )
            return {"severity": severity, "doubt": doubt, "overlooked_entities": overlooked}

        except Exception as e:
            agent_logger.warning(f"[SHM L4b] Error in overlooked evidence check (non-fatal): {e}")
            return {"severity": 0, "doubt": ""}

    # =========================================================================
    # PathRAG turn-based MicroCompaction (Inspired on Claude Code's time-based)
    # =========================================================================
    def apply_micro_compaction(self, messages: list[dict], preserve_tail: int = 4) -> list[dict]:
        """
        Scan the message history and clear the raw content of tools
        high volume (e.g. pathrag_search, read_document) that have already become old
        and have already been distilled by our L2 CoT Scratchpad.

        This prevents the catastrophic growth of the turn token window after turn,
        exchanging 80.000 tokens for a notice [Cross memory consolidated in Scratchpad].

        preserve_tail delimits the number of untouched messages from the end of the array
        so that the immediately recent tools have their raw response guaranteed for reading.
        """
        if len(messages) <= preserve_tail:
            return messages

        # Fix Quote: pathrag_search and read_document REMOVED from this list.
        # They are the Evidence Pack that LLM needs to quote correctly.
        # We only compact light tools whose contents have already been distilled in Scratchpad L2.
        heavy_tools = ["exact_search", "locate_section", "read_chunk_detail"]
        compacted_count = 0

        # It only operates on the old message slice
        boundary = len(messages) - preserve_tail
        for i in range(1, boundary):  # Index 0 is system
            msg = messages[i]
            # Find tool return messages
            if msg.get("role") == "tool" and msg.get("name") in heavy_tools:
                raw_content = str(msg.get("content", ""))
                # If the payload is greater than 150 characters, we compact
                if len(raw_content) > 150 and not raw_content.startswith(
                    "[Old tool result content cleared"
                ):
                    agent_logger.debug(
                        f"[MicroCompact] Clearing {len(raw_content)} chars from tool '{msg.get('name')}' in short-term memory."
                    )
                    # The tag mimics claude-code: "[Old tool result content cleared]"
                    messages[i]["content"] = (
                        "[Old tool result content cleared - Payload consolidated in the System Prompt Scratchpad to relieve cognitive overload]"
                    )
                    compacted_count += 1

        if compacted_count > 0:
            agent_logger.info(
                f"[MicroCompact] {compacted_count} old tool responses swept from 'messages'. Window thermal load relieved."
            )

        return messages

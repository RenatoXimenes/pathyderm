import hashlib
import json
import logging
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from pathyderm.generation.citations.source_registry import SourceRegistry

agent_logger = logging.getLogger("PathRAG_Agent")


class SessionMemory:
    """
    Self-Healing Memory (SHM)
    Implementation inspired by claude code for RAG agents in long sessions.

    Camadas:
    - L1 (MicroCompact): Trunca large payloads and deduplicates tool results already read in the same session.
    - L2 (Scratchpad): An updated dictionary every N iterations using LLM, focusing
                     in what we know (facts), current state and errors.
    - L3 (Ground Truth): Before submitting an answer, the agent validates facts based on Chunks.
    """

    def __init__(self, thread_uuid: str):
        self.thread_uuid = thread_uuid
        self.scratchpad = {
            "current_state": "Inicializando agente RAG.",
            "discovered_facts": [],
            "files_read": {},  # file/chunk hash -> bool (Para File Read Dedup L1)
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
    _TOOL_MAX_CHARS = {
        "keyword_search": 3000,  # Textual results — preview is enough
        "grep_search_db": 2500,  # Matches regex — pontuais
        "inspect_document": 1200,  # Headings/TOC — muito compacto
        "list_documents": 3000,  # Listagem de docs
        "exact_search": 3000,  # Exact Search
        "locate_section": 2000,  # Section Location
        "sql_query": 3000,  # SQL query results
        "manage_todos": 1500,  # Task tracker
        "web_fetch": 8000,  # Web content — maior
        "pathrag_search": 32000,  # XML documents — preservar mais (Evidence Pack)
        "read_document": 32000,  # Leitura integral — threshold alto
        "read_chunk_detail": 8000,  # Chunk pontual
        "search_worker": 5000,  # Search with extraction
    }
    _DEFAULT_MAX_CHARS = 12000

    # Delegation Hints per tool type (tool-output truncation pattern)
    _TRUNCATION_HINTS = {
        "keyword_search": "Refine a busca com termos mais específicos ou use 'spawn_worker' para análise detalhada.",
        "grep_search_db": "Refine o regex ou use 'spawn_worker' para análise detalhada do conteúdo.",
        "inspect_document": "Use 'read_document' com offset_chars para ler seções específicas.",
        "pathrag_search": "Faça buscas direcionadas para recuperar documentos específicos.",
        "read_document": "Use 'read_document' com offset_chars para ler o restante do documento.",
        "read_chunk_detail": "Os dados mais relevantes foram preservados acima.",
        "exact_search": "Refine a busca exata com termos mais específicos.",
        "list_documents": "Use 'inspect_document' nos documentos mais relevantes.",
        "sql_query": "Refine a query SQL para retornar menos resultados.",
    }
    _DEFAULT_HINT = "Use ferramentas de busca mais específicas para refinar."

    def micro_compact(self, tool_name: str, tool_result: Any, max_tokens: int = 8000) -> str:
        """
        Apply compression techniques at a tool result level before sending
        ao LLM (microCompact.ts + tool-output truncation).
        - Per-tool character limits (Claude Code maxResultSizeChars pattern)
        - Delegation hints per tool type (tool-output truncation pattern)
        - Prevents 'context overflow' by cutting giant arrays
        - Replaces Chunks returns that have already been read entirely by stub
        """
        try:
            # Serializa
            if isinstance(tool_result, str):
                result_str = tool_result
            else:
                result_str = json.dumps(tool_result, ensure_ascii=False)

            # File Read Dedup: If it is a literal file read or doc
            if tool_name in ["read_document", "read_chunk_detail"]:
                content_hash = hashlib.md5(result_str.encode()).hexdigest()
                if content_hash in self.scratchpad["files_read"]:
                    return "[Conteúdo idêntico já analisado anteriormente — omitido para economizar tokens]"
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
                    f"[SHM L1] Truncando resultado de {tool_name} ({len(result_str)} chars → {max_chars} chars limit)"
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
                                + f"\n\n[... {omitted} documentos omitidos (posições {kept_count + 1}-{total_docs}). {_hint} ...]"
                            )
                        else:
                            # Fallback: If not even the first document fits, cut into the box
                            truncation_point = result_str.rfind("</document>", 0, max_chars)
                            if truncation_point > 0:
                                truncation_point += len("</document>")
                                result_str = (
                                    result_str[:truncation_point]
                                    + f"\n\n[... documento truncado. {_hint} ...]"
                                )
                            else:
                                result_str = (
                                    result_str[:max_chars]
                                    + f"\n\n[... {len(result_str) - max_chars} chars truncados. {_hint}]"
                                )
                    else:
                        # Without structured XML documents, cut into the boldy
                        truncation_point = result_str.rfind("</document>", 0, max_chars)
                        if truncation_point > 0:
                            truncation_point += len("</document>")
                            result_str = (
                                result_str[:truncation_point]
                                + f"\n\n[... conteúdo truncado. {_hint} ...]"
                            )
                        else:
                            result_str = (
                                result_str[:max_chars]
                                + f"\n\n[... {len(result_str) - max_chars} chars truncados. {_hint}]"
                            )
                else:
                    # For other tools: XML boldy if possible, otherwise cut straight
                    truncation_point = result_str.rfind("</document>", 0, max_chars)
                    if truncation_point > 0:
                        truncation_point += len("</document>")
                        result_str = (
                            result_str[:truncation_point]
                            + f"\n\n[... conteúdo truncado. {_hint} ...]"
                        )
                    else:
                        result_str = (
                            result_str[:max_chars]
                            + f"\n\n[... {len(result_str) - max_chars} chars truncados. {_hint}]"
                        )

                return result_str

            return result_str
        except Exception as e:
            agent_logger.warning(f"Erro no micro_compact ({tool_name}): {e}", exc_info=True)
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
            agent_logger.info(
                "[TodoWrite] Todas as tarefas concluídas. Lista zerada (auto-cleanup)."
            )
            self.todos = []
        else:
            self.todos = new_todos
        self.turns_since_todo_write = 0
        return "Lista de tarefas atualizada com sucesso."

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
            else "Nenhum ainda."
        )
        errors = (
            "\n- ".join(self.scratchpad["errors_corrections"])
            if self.scratchpad["errors_corrections"]
            else "Nenhum ainda."
        )

        return f"""--- [MEMÓRIA INTERNA DO AGENTE] ---
* Estado Atual: {self.scratchpad["current_state"]}
* Fatos Consolidados:
- {facts}
* Erros e Correções (Não repita!):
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
        Reactivated with fast model (barato) to catch semantic contradictions without blocking TTFT.
        """
        if not self.scratchpad["discovered_facts"] or not chunks_context:
            return []

        facts = "\n".join(f"- {f}" for f in self.scratchpad["discovered_facts"][-5:])
        prompt = f"""Verifique se os fatos abaixo são CONSISTENTES com as citações fornecidas.
Se algum fato for contradito diretamente pelas citações, responda APENAS com o fato incorreto.
Se todos são consistentes, responda APENAS: OK

Fatos descobertos:
{facts}

Citações declaradas:
{chunks_context[:3000]}"""

        try:
            res = await llm_model_func(
                prompt_text=prompt,
                system_prompt="Você é um validador de fatos. Responda APENAS 'OK' ou liste os fatos incorretos. Sem explicações.",
            )
            if res and "OK" not in res.strip().upper()[:5]:
                agent_logger.warning(f"[SHM L3] Ground Truth detectou inconsistência: {res[:200]}")
                self.scratchpad["errors_corrections"].append(f"L3 Warning: {res[:150]}")
                return [{"warning": res[:200]}]
        except Exception as e:
            agent_logger.warning(f"[SHM L3] Erro na validação (non-fatal): {e}")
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
            return {"severity": 0, "doubt": "Resposta vazia."}

        prompt = f"""Você é um Auditor Crítico Pragmático (Devil's Advocate).
Sua função é avaliar se há CUIDADOS, EXCEÇÕES, VIESES ou PONTOS CEGOS críticos na Resposta Proposta — MAS somente aqueles FUNDAMENTADOS no contexto processual já recuperado.

Pergunta Original do Usuário:
"{original_query}"

Resposta Proposta pela IA principal:
"{proposed_answer}"

AVALIE:
1. Existe alguma interpretação alternativa EVIDENCIADA nos documentos já recuperados que contradiria isso?
2. A IA assumiu algo no texto sem considerar cláusulas de exceção PRESENTES nos trechos consultados (ex: 'É proibido, EXCETO se...')?
3. Há alguma nuance NOS DOCUMENTOS JÁ LIDOS que mudaria bruscamente a decisão (Ponto Cego Crítico)?

REGRA ABSOLUTA DE CALIBRAÇÃO:
- NÃO penalize por cenários hipotéticos sem base nos documentos (ex: "e se a empresa mudou de nome?", "e se houve reestruturação?"). Hipóteses sem evidência documental NÃO justificam severidade >= 5.
- Só atribua severidade >= 5 se você identificar uma CONTRADIÇÃO ou EXCEÇÃO CONCRETA que já aparece nos trechos recuperados.

Com base na sua análise, gere UM ÚNICO BLOCO JSON. NÃO USE TAGS MARKDOWN (```json). RETORNE APENAS O Dicionário JSON:
{{
  "severity": <numero_inteiro_entre_1_e_10>,
  "doubt": "<frase curta instigando a investigação do ponto cego. Ex: 'Você não verificou se há cláusulas de exceção no contrato', ou 'vazio' se a resposta for impecável>"
}}

DICA DE SEVERIDADE:
1-3: Resposta óbvia com baixo risco factual (ex: datas exatas, termos diretos) OU especulação sem base documental.
4-5: Nuance plausível com alguma evidência parcial nos documentos.
6-7: Contradição real identificada nos trechos — informação concreta foi ignorada.
8-10: Ponto cego gravíssimo com prova documental direta que arruína toda a análise.

RETORNE APENAS JSON VÁLIDO."""

        try:
            res = await llm_model_func(
                prompt_text=prompt,
                system_prompt="Você é um crítico de lógica. Retorne ESTRITAMENTE um JSON como requerido.",
            )
            # Extrair JSON (Llama/Gemini safe)
            json_text = res.strip()
            import re

            json_text = re.sub(r"^```(?:json)?\s*", "", json_text)
            json_text = re.sub(r"\s*```$", "", json_text)

            import json

            data = json.loads(json_text)
            severity = int(data.get("severity", 0))
            doubt = str(data.get("doubt", ""))

            agent_logger.info(
                f"[SHM L4] Actor-Critic avaliou. Severidade={severity}, Dúvida='{doubt[:100]}'"
            )
            return {"severity": severity, "doubt": doubt}

        except Exception as e:
            agent_logger.warning(
                f"[SHM L4] Erro na validação de hipóteses alternativas (non-fatal): {e}"
            )
            return {"severity": 0, "doubt": "Erro na auditoria."}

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
        - If you detect serious default (e.g. location name, date, value), it returns high severity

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
                f"[E{record.evidence_id}] (arquivo: {record.filename or 'N/A'}, pág: {record.page or '?'}):\n{preview[:400]}"
            )

        if not source_snippets:
            return {"severity": 0, "doubt": ""}

        # Limits to 8 sources to not pop context
        sources_text = "\n---\n".join(source_snippets[:8])

        prompt = f"""Você é um Auditor de Completude. Sua ÚNICA tarefa é verificar se a Resposta Proposta IGNOROU informações-chave que estão EXPLICITAMENTE presentes nos Trechos Recuperados.

Pergunta do Usuário:
"{original_query}"

Resposta Proposta pela IA:
"{proposed_answer[:1500]}"

Trechos Recuperados (Evidence Pack):
{sources_text}

INSTRUÇÕES RIGOROSAS:
1. Leia cada trecho recuperado e identifique NOMES PRÓPRIOS, LOCAIS, DATAS, VALORES, CARGOS ou ENTIDADES concretas que respondem diretamente à pergunta do usuário.
2. Verifique se a Resposta menciona OU parafraseia essas informações.
3. Se um fato-chave está nos trechos mas NÃO aparece na resposta, isso é uma OMISSÃO GRAVE.
4. NÃO penalize por informações secundárias ou detalhes processuais genéricos.
5. Foque APENAS em informações que mudariam a compreensão do usuário se incluídas.

Retorne ESTRITAMENTE um JSON (sem markdown, sem explicação):
{{
  "severity": <0-10>,
  "doubt": "<frase curta descrevendo a informação ignorada, ou vazio se nada relevante foi omitido>",
  "overlooked_entities": ["<lista de nomes/locais/fatos omitidos>"]
}}

SEVERIDADE:
0-2: Resposta cobre todos os pontos-chave dos trechos.
3-5: Algum detalhe relevante omitido (ex: data específica, cargo exato).
6-8: Informação CENTRAL ignorada (ex: nome do local de trabalho, empregador).
9-10: A resposta contradiz ou ignora completamente a evidência mais óbvia."""

        try:
            res = await llm_model_func(
                prompt_text=prompt,
                system_prompt="Você é um auditor de completude factual. Retorne APENAS JSON válido.",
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
            agent_logger.warning(f"[SHM L4b] Erro no check de evidência ignorada (non-fatal): {e}")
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

        preserve_tail delimits the amount of unspoken messages from the end of the array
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
                        f"[MicroCompact] Limpando {len(raw_content)} chars da tool '{msg.get('name')}' da memória de curto prazo."
                    )
                    # A tag imita o claude-code: "[Old tool result content cleared]"
                    messages[i]["content"] = (
                        "[Old tool result content cleared - Payload consolidado no Scratchpad do System Prompt para aliviar sobrecarga cognitiva]"
                    )
                    compacted_count += 1

        if compacted_count > 0:
            agent_logger.info(
                f"[MicroCompact] {compacted_count} respostas de ferramentas antigas varridas de 'messages'. Carga térmica da janela aliviada."
            )

        return messages

import asyncio
import json
import logging
import os
from collections.abc import AsyncGenerator
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


class AgentRunner:
    """
    New State Machine and Middleware based Orchestrator.
    This class will replace the 7.000 monolith lines preserving the Yield interface.
    """

    def __init__(self, global_config: dict, memory=None):
        self.config = global_config
        self.memory = memory
        # Persistent LLM Components
        self.llm_client = None
        self.completion_args_builder = None
        self.tool_tier_classifier = None

    async def _build_context_and_client(
        self,
        query: str,
        rag_instance: Any,
        namespace: str,
        chat_history: list,
        thread_uuid: str,
        provider: str,
        model_name: str,
        api_key_val: str,
        base_url_val: str,
        _workspace_display_name: str,
    ) -> AsyncGenerator[str, None]:
        """
        [Slice 2] Generates the Preflight TOC, initializes the OpenAI client, builds the System Prompt
        and prepares the Tool Tiers. Returns a AsyncGenerator to pass NDJSON warnings to the UI.
        """
        import asyncio
        import json
        import time

        from pathyderm.retrieval.preflight import estimate_model_capability, generate_preflight_toc

        _phase_t = time.time()

        # 1. Estima capacidade
        _model_cap = estimate_model_capability(provider, model_name, self.config)
        agent_logger.info(f"[⏱ ModelCapability] {time.time() - _phase_t:.3f}s")

        # 2. Inject Pre-Flight TOC
        _phase_t = time.time()
        try:
            toc_map = await generate_preflight_toc(
                query,
                rag_instance,
                namespace,
                self.config,
                toc_budget_tokens=_model_cap["toc_budget_tokens"],
                toc_detail_level=_model_cap["toc_detail_level"],
            )
        except Exception as e:
            agent_logger.warning(f"Preflight TOC RAG falhou e o modelo está sendo avisado: {e}")
            toc_map = ""
            yield (
                json.dumps(
                    {
                        "type": "thinking",
                        "step": {
                            "id": f"preflight_error_{int(time.time())}",
                            "type": "llm_call",
                            "tool": "record_findings",
                            "title": "Aviso: Pré-Flight RAG Indisponível",
                            "status": "warning",
                            "input": "O motor semântico falhou ao resgatar o índice (TOC) preliminar.",
                            "output": f"O sistema irá prosseguir usando apenas a busca ativa do agente. Causa do erro: {e!s}",
                        },
                    }
                )
                + "\n"
            )
        agent_logger.info(f"[⏱ PreflightTOC] {time.time() - _phase_t:.3f}s")

        # 3. Build System Prompt
        from pathyderm.lib.prompts import PROMPTS, SYSTEM_PROMPTS_REGISTRY

        user_prompts = self.config.get("system_prompts", {})

        agent_main_raw = user_prompts.get("AGENT_MAIN") or SYSTEM_PROMPTS_REGISTRY.get(
            "AGENT_MAIN", ""
        )
        citation_rules_agent = user_prompts.get("citation_rules_agent") or PROMPTS.get(
            "citation_rules_agent", ""
        )

        system_prompt = agent_main_raw.format(
            workspace_name=_workspace_display_name,
            toc_map=toc_map,
            citation_rules_agent=citation_rules_agent,
        )

        # Hotfix for local small models
        _mdl_lower = str(model_name or "").lower()
        _is_local_or_small = provider == "custom" or any(
            b in _mdl_lower for b in ["7b", "8b", "9b", "10b", "11b", "12b", "gemma"]
        )
        self.memory.scratchpad["small_model_mode"] = _is_local_or_small
        if _is_local_or_small:
            import re

            system_prompt = re.sub(
                r"# FORMATO DE RACIOCÍNIO LÓGICO \(SCRATCHPAD\).*?# POLÍTICA DE DECISÃO ÓTIMA",
                "# POLÍTICA DE DECISÃO ÓTIMA",
                system_prompt,
                flags=re.DOTALL | re.IGNORECASE,
            )

        # Instructions and Skills
        _injected_instructions = False
        try:
            from pathyderm.agents.instruction_loader import InstructionLoader
            from pathyderm.db.orm import engine as _db_engine

            _instr_loader = InstructionLoader(_db_engine)
            _instructions = await asyncio.to_thread(_instr_loader.load_instructions, namespace)
            if _instructions:
                _merged = _instr_loader.merge_instructions(_instructions)
                if _merged.strip():
                    system_prompt += "\n\n# Instruções do Administrador\n" + _merged + "\n"
                    _injected_instructions = True
        except Exception:
            pass

        if not _injected_instructions:
            domain_guidance = self.config.get("agent_domain_guidance")
            if domain_guidance and domain_guidance.strip():
                system_prompt += "\n\n# Guia de Domínio\n" + domain_guidance.strip() + "\n"

        # Skills (Replacering AGENT_TOOLS_SCHEMA dependency by ToolRegistry export)
        _active_skill = None
        try:
            from pathyderm.agents.skill_loader import apply_skill, detect_skill_in_query, load_skill
            from pathyderm.agents.tools.schemas import AGENT_TOOLS_SCHEMA

            _skill_name, _clean_query = detect_skill_in_query(query)
            if _skill_name:
                _active_skill = load_skill(_skill_name)
                if _active_skill:
                    system_prompt, _skill_filtered_tools = apply_skill(
                        _active_skill, system_prompt, AGENT_TOOLS_SCHEMA
                    )
                    query = _clean_query
        except Exception:
            pass

        # Memory Parity
        if chat_history and len(chat_history) > 0:
            _hist_buffer = []
            for msg in chat_history[-6:]:
                role_name = "USUÁRIO" if msg.get("role") == "user" else "AGENTE"
                content = msg.get("content", "")
                if len(content) > 1200:
                    content = content[:1200] + " ... [truncado]"
                _hist_buffer.append(f"{role_name}:\n{content}")
            hist_text = "\n\n".join(_hist_buffer)
            system_prompt += (
                "\n\n# Histórico Recente da Conversa\n"
                "<conversation_history>\n" + hist_text + "\n</conversation_history>\n"
            )

        self.state.messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": query},
        ]
        self.state.system_prompt = system_prompt
        self.state.query = query

        # 4. Inicializa o Client LLM
        from pathyderm.llm.gemini_oauth_agent import get_gemini_oauth_agent_client
        from pathyderm.llm.openai import _get_openai_async_client

        if not base_url_val:
            _provider_base_urls = {
                "openrouter": "https://openrouter.ai/api/v1",
                "deepseek": "https://api.deepseek.com/v1",
                "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "google_oauth": "https://generativelanguage.googleapis.com/v1beta/openai/",
                "deepinfra": "https://api.deepinfra.com/v1/openai",
                "mimo": "https://api.xiaomimimo.com/v1",
                "moonshot": "https://api.moonshot.cn/v1",
                "openai": "https://api.openai.com/v1",
                "openai_oauth": "https://api.openai.com/v1",
            }
            base_url_val = _provider_base_urls.get(provider)
            if not base_url_val and provider != "custom":
                base_url_val = "https://api.openai.com/v1"

        if (
            provider in ("gemini", "google_oauth")
            and isinstance(api_key_val, str)
            and api_key_val.startswith("oauth:")
        ):
            self.llm_client = get_gemini_oauth_agent_client(api_key_val, 300.0)
        else:
            self.llm_client = _get_openai_async_client(api_key_val, base_url_val, 300.0)

        # 5. Build Completion Args Builder
        llm_kwargs = self.config.get("llm_model_kwargs", {}) or {}
        safe_kwargs = dict(llm_kwargs)
        for k in [
            "provider",
            "agent_mode",
            "thread_uuid",
            "thread_uuid_for_audit",
            "folder_id",
            "folder_id_for_audit",
            "namespace",
            "model",
            "api_key",
            "base_url",
            "temperature",
            "top_p",
            "enable_reasoning",
            "enable_reasoning_main",
            "enable_reasoning_worker",
            "enable_reasoning_keyword",
        ]:
            safe_kwargs.pop(k, None)

        _addon = self.config.get("addon_params", {})
        _reasoning_main = _addon.get("enable_reasoning_main", False)
        _show_reasoning_main = _addon.get("show_reasoning_main", True)

        def _completion_args_builder(mdl: str, overrides: dict = None, role: str = "main") -> dict:
            from pathyderm.llm.model_registry import ModelRegistry

            args = dict(safe_kwargs)
            if overrides:
                args.update(overrides)
            if "temperature" not in args:
                args["temperature"] = 0.1
            if "max_tokens" not in args:
                _ctx_limit = self.config.get("llm_model_max_token_size", 32000)
                _ctx_injected = self.config.get("max_token_for_text_unit", 4000)
                _safe_max = max(4000, _ctx_limit - _ctx_injected - 2000)
                args["max_tokens"] = min(8192, _safe_max)

            reasoning_type = ModelRegistry.classify_reasoning(mdl, provider)
            _role_reasoning = {"main": _reasoning_main}.get(role, False)

            if reasoning_type == "native":
                args.pop("temperature", None)
                args.pop("top_p", None)

            if reasoning_type == "hybrid" and ("openrouter" in provider or "deepinfra" in provider):
                if _role_reasoning:
                    existing_extra = args.pop("extra_body", {}) or {}
                    existing_extra["reasoning"] = {"enabled": True, "effort": "medium"}
                    existing_extra["include_reasoning"] = (
                        _show_reasoning_main if role == "main" else False
                    )
                    args["extra_body"] = existing_extra

            args["model"] = mdl
            if "openrouter" in provider or "openrouter" in mdl:
                if "extra_headers" not in args:
                    args["extra_headers"] = {
                        "HTTP-Referer": "https://pathrag.ai",
                        "X-Title": "PathRAG",
                    }
            if (
                provider == "custom"
                or "custom" in mdl.lower()
                or "localhost" in str(safe_kwargs.get("base_url", ""))
            ):
                args["frequency_penalty"] = args.get("frequency_penalty", 0.6)
                args["presence_penalty"] = args.get("presence_penalty", 0.6)
                if "stop" not in args:
                    args["stop"] = ["<|im_end|>", "<|eot_id|>", "</s>", "<|endoftext|>"]
            return args

        self.completion_args_builder = _completion_args_builder

        # 6. Tool Tier Classifier
        def _classifier(q: str) -> str:
            q_lower = q.lower().strip()
            _full_signals = [
                "compare",
                "comparar",
                "diferença entre",
                "versus",
                " vs ",
                "todos os ",
                "todas as ",
                "cada um",
                "cada documento",
                "analise todos",
                "analise cada",
                "resuma todos",
                "liste todos",
                "extraia de todos",
                "cruze",
                "passo a passo",
                "detalhadamente",
                "análise completa",
                "relatório",
                "parecer",
                "documento completo",
                "calcul",
                "tabela com",
                "planilha",
                "script",
                "código",
            ]
            for signal in _full_signals:
                if signal in q_lower:
                    return "full"
            if q_lower.count("?") >= 2:
                return "full"
            _standard_signals = [
                "regex",
                "grep",
                "padrão",
                "inspecion",
                "estrutura do",
                "listar",
                "documentos disponíveis",
                "quantos doc",
                "trecho exato",
                "citar",
                "citação",
                "referência exata",
            ]
            for signal in _standard_signals:
                if signal in q_lower:
                    return "standard"
            return "core"

        self.tool_tier_classifier = _classifier

    async def run_query_stream(
        self,
        query: str,
        rag_instance: Any,
        namespace: str,
        # Maintaining compatibility with original signature
        chat_history: list = None,
        context_data: dict = None,
        session_id: str = None,
        max_iterations: int = 5,
    ) -> AsyncGenerator[str, None]:
        import time

        from pathyderm.agents.session_memory import SessionMemory

        # Session_id default is treated if not provided
        thread_uuid = session_id or "default_session"

        # 1. Memory Instancy if there is no
        if self.memory is None:
            self.memory = SessionMemory(thread_uuid=thread_uuid)

        total_start_time = time.time()
        _phase_t = time.time()

        # --- SESSION PERSISTENCE: Try to resume previous session ---
        _session_persistence = None
        try:
            from pathyderm.agents.session_persistence import SessionPersistence
            from pathyderm.db.orm import engine as _db_engine

            _session_persistence = SessionPersistence(_db_engine)
            _prev_checkpoint = await asyncio.to_thread(
                _session_persistence.load_checkpoint, thread_uuid
            )

            if _prev_checkpoint and (
                _prev_checkpoint.get("discovered_facts")
                or _prev_checkpoint.get("valid_document_ids")
            ):
                import re as _restore_re

                _raw_facts = _prev_checkpoint.get("discovered_facts", [])
                if isinstance(_raw_facts, str):
                    _raw_facts = [_raw_facts] if _raw_facts.strip() else []
                elif not isinstance(_raw_facts, list):
                    _raw_facts = list(_raw_facts) if _raw_facts else []

                _clean_facts = []
                for _f in _raw_facts:
                    _cleaned = _restore_re.sub(
                        r"\s*\[E\d+(?:(?:,\s*E\d+)*|(?:\|[^\]]+)?)\]", "", str(_f)
                    ).strip()
                    _cleaned = _restore_re.sub(r"\s*\[id_doc:[^\]]+\]", "", _cleaned).strip()
                    if _cleaned:
                        _clean_facts.append(_cleaned)
                if _clean_facts:
                    self.memory.scratchpad["discovered_facts"] = _clean_facts

                _raw_ids = _prev_checkpoint.get("valid_document_ids", [])
                _clean_ids = [vid for vid in _raw_ids if vid and not str(vid).strip().isdigit()]
                self.memory.scratchpad["valid_document_ids"] = _clean_ids

                agent_logger.info(
                    f"[AgentRunner] Sessão anterior restaurada — {len(_clean_facts)} fatos, {len(_clean_ids)} referências"
                )
        except Exception as _sp_err:
            agent_logger.debug(
                f"[AgentRunner] Não foi possível carregar sessão anterior: {_sp_err}"
            )

        # --- AUTO-MEMORY: Loads learning of namespace ---
        if (
            _session_persistence
            and not self.memory.scratchpad.get("discovered_facts")
            and not self.memory.scratchpad.get("valid_document_ids")
        ):
            try:
                _ns_memory = await asyncio.to_thread(
                    _session_persistence.load_namespace_memory, namespace
                )
                if _ns_memory and _ns_memory.get("facts"):
                    import re as _restore_re

                    _ns_raw_facts = _ns_memory["facts"][:10]
                    _ns_clean_facts = []
                    for _nf in _ns_raw_facts:
                        _nfc = _restore_re.sub(
                            r"\s*\[E\d+(?:(?:,\s*E\d+)*|(?:\|[^\]]+)?)\]", "", str(_nf)
                        ).strip()
                        _nfc = _restore_re.sub(r"\s*\[id_doc:[^\]]+\]", "", _nfc).strip()
                        if _nfc:
                            _ns_clean_facts.append(_nfc)
                    if _ns_clean_facts:
                        self.memory.scratchpad["discovered_facts"] = _ns_clean_facts

                    for _vid in _ns_memory.get("valid_ids") or []:
                        _vid_str = str(_vid).strip()
                        if not _vid_str.isdigit():
                            if _vid_str not in self.memory.scratchpad.get("valid_document_ids", []):
                                self.memory.scratchpad.setdefault("valid_document_ids", []).append(
                                    _vid_str
                                )

                    agent_logger.info(f"[AgentRunner] AutoMemory herdada para {namespace}")
            except Exception as _am_err:
                agent_logger.debug(
                    f"[AgentRunner] Falha ao carregar memória do namespace: {_am_err}"
                )

        # --- EVENT BUS ---
        try:
            from pathyderm.streaming.event_bus import create_default_event_bus

            _event_bus = create_default_event_bus()
            _event_bus.emit(
                "session_start",
                {"thread_uuid": thread_uuid, "query": query, "namespace": namespace},
            )
        except Exception as _bus_err:
            agent_logger.debug(f"[AgentRunner] Falha EventBus: {_bus_err}")

        # --- YIELD INITIAL THINKING STEP ---
        _boot_facts = len(self.memory.scratchpad.get("discovered_facts", []))
        _boot_ids = len(self.memory.scratchpad.get("valid_document_ids", []))
        _workspace_display_name = namespace

        try:
            if "folder_" in namespace:
                _fid_str = namespace.split("folder_")[-1]
                if _fid_str.isdigit():
                    from sqlalchemy import text

                    from pathyderm.db.orm import engine as _db_engine

                    with _db_engine.connect() as conn:
                        _res = conn.execute(
                            text("SELECT name FROM folders WHERE id = :fid"),
                            {"fid": int(_fid_str)},
                        ).fetchone()
                        if _res and _res.name:
                            _workspace_display_name = _res.name
        except Exception:
            pass

        _boot_items = [f"Workspace: {_workspace_display_name}"]
        if _boot_facts > 0 or _boot_ids > 0:
            _boot_items.append(
                f"Sessão anterior restaurada — {_boot_facts} fatos, {_boot_ids} referências"
            )

        yield (
            json.dumps(
                {
                    "type": "thinking",
                    "step": {
                        "id": "agent_boot",
                        "type": "reasoning",
                        "title": "Iniciando investigação (Via AgentRunner)",
                        "status": "in_progress",
                        "items": _boot_items,
                    },
                },
                ensure_ascii=False,
            )
            + "\n"
        )

        # --- LLM CONFIG RESOLUTION ---
        llm_kwargs = self.config.get("llm_model_kwargs", {}) or {}
        model_name = self.config.get("llm_model_name")
        api_key_val = llm_kwargs.get("api_key")
        base_url_val = llm_kwargs.get("base_url")

        from pathyderm.lib.resolvers import resolve_provider

        explicit_provider = llm_kwargs.get("provider") or self.config.get("llm_provider")
        provider = resolve_provider(model_name, explicit_provider)

        if (
            provider in ("", "unknown")
            and isinstance(api_key_val, str)
            and api_key_val.startswith("oauth:")
        ):
            if "gemini" in str(model_name or "").lower():
                provider = "gemini"
            else:
                raise ValueError(
                    "Provider is required for OAuth keys. Define llm_model_kwargs.provider explicitly."
                )

        if not api_key_val:
            if provider == "openai":
                api_key_val = self.config.get("keyword_extraction_api_keys", {}).get("openai")
                if not api_key_val:
                    api_key_val = os.environ.get("OPENAI_API_KEY", "")

        yield (
            json.dumps(
                {
                    "type": "message",
                    "content": f"Aviso: Slice 1 Portado com Sucesso. Provider detectado: {provider}",
                }
            )
            + "\n"
        )

        # 7. Start Preflight and Start Customers (Slice 2)
        async for _status in self._build_context_and_client(
            query,
            rag_instance,
            namespace,
            chat_history,
            thread_uuid,
            provider,
            model_name,
            api_key_val,
            base_url_val,
            _workspace_display_name,
        ):
            yield _status

        yield (
            json.dumps(
                {
                    "type": "message",
                    "content": "Aviso: Slice 2 (System Prompt & Preflight) Portado com Sucesso.",
                }
            )
            + "\n"
        )

        # 8. Run Action Loop (Slice 3)
        # TODO (Phase 3): agent_query_stream today rebuilds all bootstrap internally
        # (session_bootstrap.py). The preflight_payload below is prepared for when
        # the signature to accept it and the bootstrap can be skipped
        # AgentRunner is orphaned (no caller in production) and the stable path is
        # stream.py → agent_query_stream direto.
        from pathyderm.agents.agent_engine import agent_query_stream

        async for chunk in agent_query_stream(
            query=query,
            rag_instance=rag_instance,
            global_config=self.config,
            thread_uuid=thread_uuid,
            namespace=namespace,
            max_iterations=max_iterations,
            history_messages=chat_history,
        ):
            yield chunk

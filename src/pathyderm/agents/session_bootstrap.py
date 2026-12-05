"""
[Slice 12] Session Bootstrap — Extracted from agent_engine.py (Strangler Fig)

Responsible for all pre-loop engine startup:
- Profiler setup
- SessionMemory + SessionPersistence (checkpoint restore)
- AutoMemory (namespace memory)
- EventBus initialization
- Boot yield (NDJSON thinking step)
- ConfigResolver + LLM client
- Preflight TOC
- System Prompt assembly (Skills, InstructionLoader, Memory Parity)
- PlanningFlow detection
- Model function closures (temp_model_func, fast_model_func)
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")


@dataclass
class BootstrapResult:
    """Result of the bootstrap phase — it contains all the objects needed for the action loop."""

    # Core
    memory: Any
    client: Any
    system_prompt: str
    query: str  # It may have been altered by skill
    messages: list

    # Config
    provider: str
    model_name: str
    api_key_val: str
    config_resolver: Any

    # Profiler
    total_start_time: float
    profiler_timeline: list
    profiler_totals: dict
    prof_start: Any  # callable
    prof_end: Any  # callable

    # Services
    session_persistence: Any = None
    event_bus: Any = None

    # State
    iteration: int = 0
    effective_max_iterations: int = 5
    final_answer: str = ""
    final_citations: list = field(default_factory=list)
    final_confidence: float = 0.0

    # Planning
    execution_plan: list = None
    current_step_index: int = 0

    # Loop state
    transition_reason: str = None
    max_output_recovery_count: int = 0
    MAX_OUTPUT_RECOVERY_LIMIT: int = 3

    # Skills
    skill_filtered_tools: list = None

    # Callables
    temp_model_func: Any = None
    fast_model_func: Any = None
    build_completion_args: Any = None
    resolve_worker_config: Any = None
    get_search_worker_model: Any = None

    # Display
    workspace_display_name: str = ""


def _sanitize_facts(raw_facts, restore_re=None) -> list:
    """Sanitizes restored events from previous session by removing stale tags."""
    if restore_re is None:
        restore_re = re
    if isinstance(raw_facts, str):
        raw_facts = [raw_facts] if raw_facts.strip() else []
    elif not isinstance(raw_facts, list):
        raw_facts = list(raw_facts) if raw_facts else []
    clean = []
    for f in raw_facts:
        cleaned = restore_re.sub(r"\s*\[E\d+(?:(?:,\s*E\d+)*|(?:\|[^\]]+)?)\]", "", str(f)).strip()
        cleaned = restore_re.sub(r"\s*\[id_doc:[^\]]+\]", "", cleaned).strip()
        if cleaned:
            clean.append(cleaned)
    return clean


def _filter_stale_ids(raw_ids) -> list:
    """Filters integrated-only IDs that are remnants of old sessions."""
    return [vid for vid in raw_ids if vid and not str(vid).strip().isdigit()]


async def bootstrap_agent_session(
    query: str,
    rag_instance: Any,
    global_config: dict,
    thread_uuid: str,
    namespace: str,
    max_iterations: int = 5,
    history_messages: list | None = None,
) -> AsyncGenerator[str | BootstrapResult, None]:
    """
    Agentic engine bootstrap phase. Emitte yields NDJSON for frontend
    and produces a BootstrapResult as the last item of the generator.
    """
    total_start_time = time.time()

    # --- Profiler ---
    profiler_timeline = []
    profiler_totals = {}

    def _prof_start(
        label: str, agent: str = "Orquestrador", tool: str = "", input_summary: str = ""
    ) -> dict:
        span = {
            "label": label,
            "agent": agent,
            "tool": tool,
            "input_summary": input_summary[:200] if input_summary else "",
            "output_summary": "",
            "start_s": time.time() - total_start_time,
            "_abs_start": time.time(),
            "duration_s": 0,
            "children": [],
        }
        return span

    def _prof_end(span: dict, output_summary: str = ""):
        span["duration_s"] = round(time.time() - span["_abs_start"], 3)
        span["output_summary"] = output_summary[:300] if output_summary else ""
        del span["_abs_start"]
        profiler_timeline.append(span)
        cat = span.get("tool") or span.get("label", "other")
        profiler_totals[cat] = profiler_totals.get(cat, 0) + span["duration_s"]

    # --- SessionMemory ---
    from pathyderm.agents.session_memory import SessionMemory

    memory = SessionMemory(thread_uuid=thread_uuid)

    # --- SESSION PERSISTENCE ---
    _phase_t = time.time()
    _session_persistence = None
    try:
        from pathyderm.agents.session_persistence import SessionPersistence
        from pathyderm.db.orm import engine as _db_engine

        _session_persistence = SessionPersistence(_db_engine)
        _prev_checkpoint = await asyncio.to_thread(
            _session_persistence.load_checkpoint, thread_uuid
        )
        if _prev_checkpoint and (
            _prev_checkpoint.get("discovered_facts") or _prev_checkpoint.get("valid_document_ids")
        ):
            _clean_facts = _sanitize_facts(_prev_checkpoint.get("discovered_facts", []))
            if _clean_facts:
                memory.scratchpad["discovered_facts"] = _clean_facts

            _raw_ids = _prev_checkpoint.get("valid_document_ids", [])
            _clean_ids = _filter_stale_ids(_raw_ids)
            _stale_count = len(_raw_ids) - len(_clean_ids)
            memory.scratchpad["valid_document_ids"] = _clean_ids
            if _stale_count > 0:
                agent_logger.warning(
                    f"[SessionPersistence] Stripped {_stale_count} stale integer-only IDs from restored session"
                )
            agent_logger.info(
                f"[SessionPersistence] Sessão anterior restaurada — "
                f"{len(_clean_facts)} fatos, {len(_clean_ids)} referências"
            )
    except Exception as _sp_err:
        agent_logger.debug(
            f"[SessionPersistence] Não foi possível carregar sessão anterior: {_sp_err}"
        )

    # --- AUTO-MEMORY ---
    if (
        _session_persistence
        and not memory.scratchpad.get("discovered_facts")
        and not memory.scratchpad.get("valid_document_ids")
    ):
        try:
            _ns_memory = await asyncio.to_thread(
                _session_persistence.load_namespace_memory, namespace
            )
            if _ns_memory and _ns_memory.get("facts"):
                _ns_clean_facts = _sanitize_facts(_ns_memory["facts"][:10])
                if _ns_clean_facts:
                    memory.scratchpad["discovered_facts"] = _ns_clean_facts

                for _vid in _ns_memory.get("valid_ids") or []:
                    _vid_str = str(_vid).strip()
                    if _vid_str.isdigit():
                        continue
                    if _vid_str not in memory.scratchpad.get("valid_document_ids", []):
                        memory.scratchpad.setdefault("valid_document_ids", []).append(_vid_str)
                agent_logger.info(
                    f"[AutoMemory] Memória do namespace '{namespace}' carregada — "
                    f"{len(_ns_clean_facts)} fatos herdados (sanitizados) de sessões anteriores"
                )
        except Exception as _am_err:
            agent_logger.debug(f"[AutoMemory] Falha ao carregar memória do namespace: {_am_err}")

    agent_logger.info(f"[⏱ SessionPersistence+AutoMemory] {time.time() - _phase_t:.3f}s")

    # --- EVENT BUS ---
    _phase_t = time.time()
    _event_bus = None
    try:
        from pathyderm.streaming.event_bus import create_default_event_bus

        _event_bus = create_default_event_bus()
        _event_bus.emit(
            "session_start",
            {"thread_uuid": thread_uuid, "query": query, "namespace": namespace},
        )
    except Exception as _bus_err:
        agent_logger.debug(f"[EventBus] Falha ao inicializar: {_bus_err}")
    agent_logger.info(f"[⏱ EventBus] {time.time() - _phase_t:.3f}s")

    # --- BOOT YIELD ---
    _phase_t = time.time()
    _boot_facts = len(memory.scratchpad.get("discovered_facts", []))
    _boot_ids = len(memory.scratchpad.get("valid_document_ids", []))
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
    except Exception as _e:
        agent_logger.debug(f"Falha ao resolver nome do folder: {_e}")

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
                    "title": "Iniciando investigação",
                    "status": "in_progress",
                    "items": _boot_items,
                },
            },
            ensure_ascii=False,
        )
        + "\n"
    )

    # --- CONFIG RESOLVER ---
    from pathyderm.agents.config_resolver import ConfigResolver

    _config_resolver = ConfigResolver(global_config, agent_logger)
    provider = _config_resolver.provider
    model_name = _config_resolver.model_name
    api_key_val = _config_resolver.api_key_val
    client = _config_resolver.get_main_client()
    agent_logger.info(f"[⏱ ProviderSetup] {time.time() - _phase_t:.3f}s")

    # --- PREFLIGHT TOC ---
    _phase_t = time.time()
    from pathyderm.retrieval.preflight import (
        estimate_model_capability,
        generate_preflight_toc,
    )

    # Run the capability estimate ONCE and propagate to global_config.
    # Downstream consumers (e.g. citefix_pipeline for skip from LLM fallback in
    # small models) leem `_est_params_b` and `_context_window` instead of
    # recalculate probe. Cheap: ~0s when server responds to /v1/models.
    _model_cap = estimate_model_capability(provider, model_name, global_config)
    global_config["_est_params_b"] = _model_cap["est_params_b"]
    global_config["_context_window"] = _model_cap["context_window"]
    global_config["_toc_budget_tokens"] = _model_cap["toc_budget_tokens"]
    agent_logger.info(
        f"[ModelCapability] {provider}/{model_name}: "
        f"params={_model_cap['est_params_b']}B, ctx={_model_cap['context_window']}, "
        f"toc_budget={_model_cap['toc_budget_tokens']} ({_model_cap['toc_detail_level']})"
    )

    toc_map = await generate_preflight_toc(query, rag_instance, namespace)
    agent_logger.info(f"[⏱ PreflightTOC] {time.time() - _phase_t:.3f}s")

    # --- SYSTEM PROMPT ---
    from pathyderm.lib.prompts import PROMPTS, SYSTEM_PROMPTS_REGISTRY

    user_prompts = global_config.get("system_prompts", {})

    agent_main_raw = user_prompts.get("AGENT_MAIN") or SYSTEM_PROMPTS_REGISTRY.get("AGENT_MAIN", "")
    citation_rules_agent = user_prompts.get("citation_rules_agent") or PROMPTS.get(
        "citation_rules_agent", ""
    )

    system_prompt = agent_main_raw.format(
        workspace_name=_workspace_display_name,
        toc_map=toc_map,
        citation_rules_agent=citation_rules_agent,
    )

    # Hotfix for small local models
    _mdl_lower = model_name.lower()
    _is_local_or_small = provider == "custom" or any(
        b in _mdl_lower for b in ["7b", "8b", "9b", "10b", "11b", "12b", "gemma"]
    )
    if _is_local_or_small:
        system_prompt = re.sub(
            r"# FORMATO DE RACIOCÍNIO LÓGICO \(SCRATCHPAD\).*?# POLÍTICA DE DECISÃO ÓTIMA",
            "# POLÍTICA DE DECISÃO ÓTIMA",
            system_prompt,
            flags=re.DOTALL | re.IGNORECASE,
        )
        system_prompt += (
            "\n\n# INSTRUÇÃO CRÍTICA PARA USO DE FERRAMENTAS:\n"
            "Você é um agente. Você DEVE chamar UMA ferramenta ao invés de responder diretamente.\n"
            "Digite o formato abaixo NO FINAL do seu texto para executar a ação:\n"
            'Formato exato obrigatório: [nome_da_ferramenta(argumento="valor")]\n\n'
            'Exemplo para pesquisar: [pathrag_search(query="o que quero buscar")]\n'
            'Exemplo para responder: [submit_answer(answer="sua resposta final aqui")]\n'
            "NUNCA use JSON. NUNCA misture diferentes ferramentas."
        )

    # --- INSTRUCTION LOADER ---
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
                agent_logger.info(
                    f"[InstructionLoader] {len(_instructions)} instruções injetadas "
                    f"({len(_merged)} chars)"
                )
    except Exception as _il_err:
        agent_logger.debug(f"[InstructionLoader] Falha: {_il_err}")

    if not _injected_instructions:
        domain_guidance = global_config.get("agent_domain_guidance")
        if domain_guidance and domain_guidance.strip():
            system_prompt += "\n\n# Guia de Domínio\n" + domain_guidance.strip() + "\n"

    # --- SKILLS ---
    _phase_t = time.time()
    _skill_filtered_tools = None
    try:
        from pathyderm.agents.agent_tools import AGENT_TOOLS_SCHEMA
        from pathyderm.agents.skill_loader import (
            apply_skill,
            detect_skill_in_query,
            load_skill,
        )

        _skill_name, _clean_query = detect_skill_in_query(query)
        if _skill_name:
            _active_skill = load_skill(_skill_name)
            if _active_skill:
                system_prompt, _skill_filtered_tools = apply_skill(
                    _active_skill, system_prompt, AGENT_TOOLS_SCHEMA
                )
                query = _clean_query
                agent_logger.info(
                    f"[Skill] '{_skill_name}' ativada para esta sessão. "
                    f"Tools filtradas: {len(_skill_filtered_tools) if _skill_filtered_tools else 'todas'}"
                )
            else:
                agent_logger.warning(f"[Skill] '{_skill_name}' não encontrada, ignorando.")
    except Exception as _skill_err:
        agent_logger.debug(f"[Skill] Erro ao carregar skill: {_skill_err}")
    agent_logger.info(f"[⏱ Skills] {time.time() - _phase_t:.3f}s")

    # --- MEMORY PARITY ---
    if history_messages and len(history_messages) > 0:
        _hist_buffer = []
        for msg in history_messages[-6:]:
            role_name = "USUÁRIO" if msg.get("role") == "user" else "AGENTE"
            content = msg.get("content", "")
            if len(content) > 1200:
                content = content[:1200] + " ... [truncado]"
            _hist_buffer.append(f"{role_name}:\n{content}")
        hist_text = "\n\n".join(_hist_buffer)
        system_prompt += (
            "\n\n# Histórico Recente da Conversa\n"
            "O contexto abaixo fornece a trilha da conversa atual. "
            "EXTREMAMENTE ÚTIL para resolver anáforas e referências como 'nele', 'isso', 'desse local'.\n"
            f"<conversation_history>\n{hist_text}\n</conversation_history>\n"
        )

    # SessionMemory (self.memory) is the actual loop state machine; no
    # We duplicate AgentTurnState here. The loop consumes direct iteration/messages.
    iteration = 0
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": query},
    ]

    # [Slice 39] Token Budget Diagnostic (legacy_v1:1860-1873).
    # Structured token breakdown log in the initial prompt — essential for
    # debugging small models that shoot OverflowGuard right into iter 1.
    try:
        _sys_len = len(system_prompt)
        _toc_len = len(toc_map) if toc_map else 0
        _hist_len = len(hist_text) if "hist_text" in dir() else 0
        _query_len = len(query)
        agent_logger.info(
            f"[TokenBudget] INITIAL MESSAGE BREAKDOWN:\n"
            f"  System Prompt TOTAL: {_sys_len} chars (~{_sys_len // 4} tokens)\n"
            f"    ├─ TOC/Preflight:  {_toc_len} chars (~{_toc_len // 4} tokens)\n"
            f"    ├─ History:        {_hist_len} chars (~{_hist_len // 4} tokens)\n"
            f"    └─ Base Prompt:    {_sys_len - _toc_len - _hist_len} chars (~{(_sys_len - _toc_len - _hist_len) // 4} tokens)\n"
            f"  User Query:          {_query_len} chars\n"
            f"  TOTAL INPUT:         {_sys_len + _query_len} chars (~{(_sys_len + _query_len) // 4} tokens)"
        )
    except Exception:
        pass

    # --- PLANNING FLOW ---
    _execution_plan = None
    _current_step_index = 0

    def _detect_complex_query(q: str) -> bool:
        q_lower = q.lower()
        signals = [
            "compare",
            "comparar",
            "compare ",
            "diferença entre",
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
            "versus",
            " vs ",
            " x ",
            "passo a passo",
            "detalhadamente",
            "análise completa",
            "relatório",
            "parecer",
            "documento completo",
        ]
        for signal in signals:
            if signal in q_lower:
                return True
        if q_lower.count("?") >= 2:
            return True
        return False

    if _detect_complex_query(query):
        _execution_plan = [
            "Buscar e identificar documentos relevantes via pathrag_search ou rag_search",
            "Delegar leitura profunda via spawn_worker para extrair fatos detalhados",
            "Consolidar fatos via record_findings e verificar completude",
            "Formular e submeter resposta final com citações via submit_answer",
        ]
        agent_logger.info(
            f"[PlanningFlow] Query complexa detectada. Plano de {len(_execution_plan)} passos ativado."
        )

    # --- MODEL FUNCTION CLOSURES ---
    _build_completion_args = _config_resolver.build_completion_args
    _resolve_worker_config = _config_resolver.resolve_worker_config
    _get_search_worker_model = _config_resolver.get_search_worker_model

    async def _temp_model_func(prompt_text, system_prompt=""):
        temp_msg = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt_text},
        ]
        _args = _config_resolver.build_completion_args(model_name)
        try:
            res = await client.chat.completions.create(messages=temp_msg, **_args)
        except Exception as _e:
            if "temperature" in str(_e).lower() or "unsupported_value" in str(_e).lower():
                _args.pop("temperature", None)
                _args.pop("top_p", None)
                res = await client.chat.completions.create(messages=temp_msg, **_args)
            else:
                raise
        return res.choices[0].message.content

    async def _fast_model_func(prompt_text, system_prompt=""):
        return await _config_resolver.fast_model_func(
            prompt_text, system_prompt, _prof_start, _prof_end
        )

    effective_max_iterations = max_iterations

    agent_logger.info(
        "[PreLoop] Zero pre-classification (Claude Code pattern) — orquestrador decide tudo no loop"
    )
    agent_logger.info(f"[⏱ TOTAL PRE-LOOP] {time.time() - total_start_time:.3f}s")

    # --- YIELD FINAL: BootstrapResult ---
    yield BootstrapResult(
        memory=memory,
        client=client,
        system_prompt=system_prompt,
        query=query,
        messages=messages,
        provider=provider,
        model_name=model_name,
        api_key_val=api_key_val,
        config_resolver=_config_resolver,
        total_start_time=total_start_time,
        profiler_timeline=profiler_timeline,
        profiler_totals=profiler_totals,
        prof_start=_prof_start,
        prof_end=_prof_end,
        session_persistence=_session_persistence,
        event_bus=_event_bus,
        iteration=iteration,
        effective_max_iterations=effective_max_iterations,
        execution_plan=_execution_plan,
        current_step_index=_current_step_index,
        skill_filtered_tools=_skill_filtered_tools,
        temp_model_func=_temp_model_func,
        fast_model_func=_fast_model_func,
        build_completion_args=_build_completion_args,
        resolve_worker_config=_resolve_worker_config,
        get_search_worker_model=_get_search_worker_model,
        workspace_display_name=_workspace_display_name,
    )

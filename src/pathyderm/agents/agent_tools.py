import hashlib
import json
import logging
from typing import Any

agent_logger = logging.getLogger("PathRAG_Agent")

# --- CHANGE #2: Tool result cache (Aleph sub_query caching pattern) ---
# Deterministic, read-only tools use SHA256(tool_name + args) as cache key.
# Cache is per-session (lives in memory.scratchpad["_tool_cache"]).
_CACHEABLE_TOOLS = frozenset(
    {
        "pathrag_search",
        "keyword_search",
        "grep_search_db",
        "read_document",
        "read_chunk_detail",
        "list_documents",
        "exact_search",
        "locate_section",
        "inspect_document",
    }
)


from pathyderm.agents.tools.schemas import AGENT_TOOLS_SCHEMA, MANAGE_TODOS_SCHEMA, WEB_FETCH_SCHEMA

# -----------------------------------------------------------------------------
# INTELLIGENT TRUNCEMENT OF OUTPUT (Inspired by Claude Code maxResultSizeChars)
# -----------------------------------------------------------------------------
from pathyderm.agents.tools.utils import (
    _TRUNCATABLE_TOOLS,
    _truncate_tool_output,
)


# EXECUTORES DE FERRAMENTAS
# -----------------------------------------------------------------------------
async def execute_tool(
    tool_name: str,
    kwargs: dict[str, Any],
    rag_instance,
    global_config: dict,
    namespace: str,
    original_query: str = "",
    memory=None,
    client=None,
    build_completion_args=None,
    worker_model=None,
) -> Any:
    """Router to execute the tools."""
    # --- Tool result cache (Aleph pattern) ---
    _cache_key = None
    if memory is not None and tool_name in _CACHEABLE_TOOLS:
        try:
            _h = hashlib.sha256()
            _h.update(tool_name.encode())
            _h.update(b"\0")
            _h.update(json.dumps(kwargs, sort_keys=True, ensure_ascii=False).encode())
            _cache_key = _h.hexdigest()
            _tool_cache = memory.scratchpad.setdefault("_tool_cache", {})
            if _cache_key in _tool_cache:
                agent_logger.info(
                    f"[ToolCache] HIT para {tool_name}({list(kwargs.keys())}) — evitando chamada duplicada"
                )

                # [LATENT INTELLIGENCE: FILE_UNCHANGED_STUB]
                # If this is an extensive read tool, instead of resending 20.000 cache chars
                # for LLM (wearing context window atoa in the historic array), we returned a STUB.
                if tool_name in {"read_document", "read_chunk_detail", "inspect_document"}:
                    return (
                        "[STUB: Você já leu exatamente este documento/trecho em um turno anterior desta sessão. "
                        "O conteúdo já reside no seu contexto histórico ou rascunho de fatos. "
                        "Não desperdice recursos re-solicitando a mesma leitura; extraia a informação do que já foi lido antes.]"
                    )

                return _tool_cache[_cache_key]
        except Exception:
            _cache_key = None  # Cache failure is non-fatal

    try:
        if tool_name == "submit_answer":
            # This is captured by the main loop as break
            return "SUCCESS"

        from pathyderm.agents.tools.registry import ToolRegistry

        # Tool aliases used in legacy router
        if tool_name == "exact_search":
            tool_name = "keyword_search"
        elif tool_name == "locate_section":
            tool_name = "inspect_document"

        try:
            result = await ToolRegistry.dispatch(
                tool_name,
                kwargs=kwargs,
                rag_instance=rag_instance,
                global_config=global_config,
                original_query=original_query,
                memory=memory,
                namespace=namespace,
            )
        except KeyError:
            return f"Erro: Ferramenta desconhecida '{tool_name}'"

        if tool_name in _TRUNCATABLE_TOOLS:
            result = _truncate_tool_output(result, tool_name)

        # Cache result for deterministic tools
        if _cache_key is not None and memory is not None:
            try:
                memory.scratchpad.setdefault("_tool_cache", {})[_cache_key] = result
            except Exception:
                pass

        return result
    except Exception as e:
        agent_logger.error(f"Erro na tool {tool_name}: {e}", exc_info=True)
        return f"Erro ao executar a ferramenta: {e!s}"


# --- Specific implementations ---


# --- TodoWrite: Task Tracker Executor ---


# -------------------------------------------------------------------------
# META-COGNITIVE TOOL HICK: Reason Requirement Injection (OrchestrationBench)
# -------------------------------------------------------------------------
# Converts tool architecture to "Reasoning-Integrated Tool Selection",
# forcing the model to do Tool-Augmented Thinking (output and mental simulation
# Tool rules) BEFORE you write the parameters in JSON. This solves the
# "Intent Phalacia Blind" where LLM hallucinates the parameters of the tool.
def _inject_thought_process_parameter():
    # Includes the main schema and single schemas
    all_schemas = AGENT_TOOLS_SCHEMA + [MANAGE_TODOS_SCHEMA, WEB_FETCH_SCHEMA]

    for tool in all_schemas:
        func = tool.get("function")
        if not func:
            continue

        # Do not disturb submit_answer as the intention should be kept clean (it already has internal_reasoning)
        if func.get("name") == "submit_answer":
            continue

        params = func.get("parameters")
        if not params:
            continue

        props = params.get("properties", {})

        # Adiciona o thought_process
        props["_thought_process"] = {
            "type": "string",
            "description": "OBRIGATÓRIO: Raciocínio integrado (Reasoning-Integrated Tool Selection). Em 1-2 frases simule mentalmente: 1. Qual será o output provável desta ferramenta? 2. É a ferramenta mais estrita e correta para a intenção? Se a simulação falhar na regra, não crie a chamada (Tool-Augmented Thinking).",
        }

        # Rebuild properties by putting _thought_process FIRST (helps LLM think before acting)
        new_props = {"_thought_process": props["_thought_process"]}
        for k, v in props.items():
            if k != "_thought_process" and k != "_rationale":
                new_props[k] = v

        params["properties"] = new_props

        req = params.get("required", [])
        if "_rationale" in req:
            req.remove("_rationale")
        if "_thought_process" not in req:
            req.insert(0, "_thought_process")
        params["required"] = req


_inject_thought_process_parameter()


def _inject_rationale_parameter():
    """Compat alias for legacy scripts expecting old helper name."""
    _inject_thought_process_parameter()


# -----------------------------------------------------------------------------
# WEB FETCH — Search for external content (inspired by Claude Code WebFetch)
# -----------------------------------------------------------------------------

# Simple cache in memory with TTL 15 minutes


# ---------------------------------------------------------------------------
# RAG SEARCH — Hybrid Vector + BM25 with Reciprocal Rank Fusion
# ---------------------------------------------------------------------------
# Inspired by SurfSense's ChunksHybridSearchRetriever.
# Unlike pathrag_search (graph traversal + keywords), this sends the FULL
# natural-language question to both semantic embedding and full-text search,
# then fuses results via RRF for optimal ranking.
# ---------------------------------------------------------------------------


# --- run_python: Secure Code Execution for Document Analysis ---


# -----------------------------------------------------------------------------
# RE-EXPORTS PARA RETROCOMPATIBILIDADE DOS TESTES
# -----------------------------------------------------------------------------
